// hsolve: solves homophonic substitution ciphers with an n-gram language model.
//
// Each cipher symbol (token) is mapped to one plaintext letter. The solver runs
// simulated annealing from many random starts and keeps the keys whose
// plaintext scores best under the language model. If independent restarts
// agree on the same plaintext, that is strong evidence of a real solution.
//
// Usage:
//   hsolve --lm FILE --cipher FILE [--out FILE] [--restarts 16] [--iters 2000000]
//          [--threads 8] [--seed 1] [--t0 20] [--ent 2] [--top 8]
//
// --ent weights the entropy of the plaintext letters; without it the search
// tends to collapse onto very common letters (EEESE...).
//
// Cipher file: whitespace-separated integers. Token ids are 0..k-1; -1 marks a
// symbol to ignore (rare codes, nulls, unreadable signs); windows containing it
// are not scored.
//
// LM file ("NGLM"): magic, n (u8), alphabet size a (u8), alphabet bytes,
// a f32 unigram probabilities, then a^n f32 log-probabilities, little-endian.

use std::env;
use std::fs;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;
use std::thread;

struct Lm {
    n: usize,
    a: usize,
    alphabet: Vec<u8>,
    uni: Vec<f32>,
    tab: Vec<f32>,
}

fn load_lm(path: &str) -> Lm {
    let b = fs::read(path).unwrap_or_else(|e| panic!("cannot read lm {}: {}", path, e));
    assert!(&b[0..4] == b"NGLM", "bad lm magic");
    let n = b[4] as usize;
    let a = b[5] as usize;
    let mut off = 6;
    let alphabet = b[off..off + a].to_vec();
    off += a;
    let mut uni = Vec::with_capacity(a);
    for _ in 0..a {
        uni.push(f32::from_le_bytes(b[off..off + 4].try_into().unwrap()));
        off += 4;
    }
    let size = a.pow(n as u32);
    assert!(b.len() >= off + 4 * size, "lm file truncated");
    let mut tab = Vec::with_capacity(size);
    for i in 0..size {
        let o = off + 4 * i;
        tab.push(f32::from_le_bytes(b[o..o + 4].try_into().unwrap()));
    }
    Lm { n, a, alphabet, uni, tab }
}

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E3779B97F4A7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB);
        z ^ (z >> 31)
    }
    fn below(&mut self, n: usize) -> usize {
        (self.next() % (n as u64)) as usize
    }
    fn unit(&mut self) -> f64 {
        (self.next() >> 11) as f64 / (1u64 << 53) as f64
    }
}

struct Problem {
    ct: Vec<i32>,
    k: usize,
    pos: Vec<Vec<usize>>,
    valid: Vec<bool>,
    windows: usize,
}

fn build_problem(ct: Vec<i32>, n: usize) -> Problem {
    let k = ct.iter().copied().max().unwrap_or(-1).max(-1) as i64 + 1;
    let k = k.max(0) as usize;
    let mut pos = vec![Vec::new(); k];
    for (i, &t) in ct.iter().enumerate() {
        if t >= 0 {
            pos[t as usize].push(i);
        }
    }
    let len = ct.len();
    let mut valid = vec![false; len];
    let mut windows = 0;
    if len >= n {
        for s in 0..=(len - n) {
            if ct[s..s + n].iter().all(|&t| t >= 0) {
                valid[s] = true;
                windows += 1;
            }
        }
    }
    Problem { ct, k, pos, valid, windows }
}

#[inline]
fn window_idx(pt: &[u8], s: usize, n: usize, a: usize) -> usize {
    let mut idx = 0usize;
    for j in 0..n {
        idx = idx * a + pt[s + j] as usize;
    }
    idx
}

#[inline]
fn hterm(c: f64, m: f64) -> f64 {
    if c > 0.0 {
        let p = c / m;
        -p * p.ln()
    } else {
        0.0
    }
}

#[derive(Clone)]
struct Outcome {
    score: f64,
    ngram: f64,
    key: Vec<u8>,
}

fn solve_once(lm: &Lm, pr: &Problem, iters: usize, t0: f64, ent_w: f64, rng: &mut Rng) -> Outcome {
    let (n, a, len) = (lm.n, lm.a, pr.ct.len());
    let mut cum = vec![0f64; a];
    let mut acc = 0.0;
    for i in 0..a {
        acc += lm.uni[i] as f64;
        cum[i] = acc;
    }
    let mut key = vec![0u8; pr.k];
    for t in 0..pr.k {
        let r = rng.unit() * acc;
        let mut l = 0;
        while l < a - 1 && cum[l] < r {
            l += 1;
        }
        key[t] = l as u8;
    }
    let mut pt = vec![255u8; len];
    for i in 0..len {
        if pr.ct[i] >= 0 {
            pt[i] = key[pr.ct[i] as usize];
        }
    }
    let mut cnt = vec![0f64; a];
    let mut m: f64 = 0.0;
    for &c in &pt {
        if c != 255 {
            cnt[c as usize] += 1.0;
            m += 1.0;
        }
    }
    let m = m.max(1.0);
    let mut s_total = 0f64;
    if len >= n {
        for s in 0..=(len - n) {
            if pr.valid[s] {
                s_total += lm.tab[window_idx(&pt, s, n, a)] as f64;
            }
        }
    }
    let w = pr.windows.max(1) as f64;
    let mut h: f64 = cnt.iter().map(|&c| hterm(c, m)).sum();
    let mut cur = s_total / w + ent_w * h;
    let mut best = Outcome { score: cur, ngram: s_total / w, key: key.clone() };
    let movable: Vec<usize> = (0..pr.k).filter(|&t| !pr.pos[t].is_empty()).collect();
    if movable.is_empty() || len < n {
        return best;
    }
    let mut stamp = vec![0u32; len];
    let mut st: u32 = 0;
    let mut affected: Vec<usize> = Vec::with_capacity(4096);
    for it in 0..iters {
        let temp = t0 * (1.0 - it as f64 / iters as f64);
        let t = movable[rng.below(movable.len())];
        let old = key[t];
        let mut new = rng.below(a - 1) as u8;
        if new >= old {
            new += 1;
        }
        st = st.wrapping_add(1);
        if st == 0 {
            stamp.iter_mut().for_each(|x| *x = 0);
            st = 1;
        }
        affected.clear();
        for &p in &pr.pos[t] {
            let lo = p.saturating_sub(n - 1);
            let hi = p.min(len - n);
            let mut s = lo;
            while s <= hi {
                if pr.valid[s] && stamp[s] != st {
                    stamp[s] = st;
                    affected.push(s);
                }
                s += 1;
            }
        }
        let mut old_sum = 0f64;
        for &s in &affected {
            old_sum += lm.tab[window_idx(&pt, s, n, a)] as f64;
        }
        for &p in &pr.pos[t] {
            pt[p] = new;
        }
        let mut new_sum = 0f64;
        for &s in &affected {
            new_sum += lm.tab[window_idx(&pt, s, n, a)] as f64;
        }
        let occ = pr.pos[t].len() as f64;
        let (co, cn) = (cnt[old as usize], cnt[new as usize]);
        let h_new = if ent_w != 0.0 {
            h - hterm(co, m) - hterm(cn, m) + hterm(co - occ, m) + hterm(cn + occ, m)
        } else {
            h
        };
        let cand = (s_total + new_sum - old_sum) / w + ent_w * h_new;
        let d_raw = (cand - cur) * w;
        let accept = d_raw >= 0.0 || (temp > 0.0 && rng.unit() < (d_raw / temp).exp());
        if accept {
            key[t] = new;
            s_total += new_sum - old_sum;
            cnt[old as usize] -= occ;
            cnt[new as usize] += occ;
            h = h_new;
            cur = cand;
            if cur > best.score {
                best.score = cur;
                best.ngram = s_total / w;
                best.key.copy_from_slice(&key);
            }
        } else {
            for &p in &pr.pos[t] {
                pt[p] = old;
            }
        }
    }
    best
}

fn plaintext(pr: &Problem, lm: &Lm, key: &[u8]) -> String {
    pr.ct
        .iter()
        .map(|&t| if t < 0 { '?' } else { lm.alphabet[key[t as usize] as usize] as char })
        .collect()
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let (mut lm_path, mut cipher_path, mut out_path) = (String::new(), String::new(), String::new());
    let (mut restarts, mut iters, mut seed, mut threads) = (16usize, 2_000_000usize, 1u64, 8usize);
    let (mut t0, mut ent_w, mut top) = (20.0f64, 2.0f64, 8usize);
    let mut i = 1;
    while i < args.len() {
        let v = args.get(i + 1).cloned().unwrap_or_default();
        match args[i].as_str() {
            "--lm" => lm_path = v,
            "--cipher" => cipher_path = v,
            "--out" => out_path = v,
            "--restarts" => restarts = v.parse().expect("restarts"),
            "--iters" => iters = v.parse().expect("iters"),
            "--seed" => seed = v.parse().expect("seed"),
            "--threads" => threads = v.parse().expect("threads"),
            "--t0" => t0 = v.parse().expect("t0"),
            "--ent" => ent_w = v.parse().expect("ent"),
            "--top" => top = v.parse().expect("top"),
            other => panic!("unknown argument {}", other),
        }
        i += 2;
    }
    let lm = load_lm(&lm_path);
    let text = fs::read_to_string(&cipher_path).expect("read cipher");
    let ct: Vec<i32> = text.split_whitespace().map(|x| x.parse().expect("token")).collect();
    let pr = build_problem(ct, lm.n);

    let next = AtomicUsize::new(0);
    let results: Mutex<Vec<Outcome>> = Mutex::new(Vec::new());
    thread::scope(|sc| {
        for _ in 0..threads.max(1) {
            sc.spawn(|| loop {
                let r = next.fetch_add(1, Ordering::SeqCst);
                if r >= restarts {
                    break;
                }
                let mut rng = Rng(seed.wrapping_mul(0x2545F4914F6CDD1D) ^ (r as u64 + 1).wrapping_mul(0x9E3779B97F4A7C15));
                let o = solve_once(&lm, &pr, iters, t0, ent_w, &mut rng);
                results.lock().unwrap().push(o);
            });
        }
    });
    let mut res = results.into_inner().unwrap();
    res.sort_by(|x, y| y.score.partial_cmp(&x.score).unwrap());
    let best = res[0].clone();
    let best_pt: Vec<char> = plaintext(&pr, &lm, &best.key).chars().collect();
    let scored = best_pt.iter().filter(|&&c| c != '?').count().max(1) as f64;
    let mut runs = String::new();
    for (j, o) in res.iter().take(top.max(1)).enumerate() {
        let p: Vec<char> = plaintext(&pr, &lm, &o.key).chars().collect();
        let same = p.iter().zip(best_pt.iter()).filter(|(x, y)| **x != '?' && x == y).count() as f64;
        if j > 0 {
            runs.push(',');
        }
        runs.push_str(&format!("{{\"score\":{:.5},\"ngram\":{:.5},\"agree\":{:.4}}}", o.score, o.ngram, same / scored));
    }
    let key_str: String = best
        .key
        .iter()
        .enumerate()
        .map(|(t, &l)| if pr.pos[t].is_empty() { '?' } else { lm.alphabet[l as usize] as char })
        .collect();
    let json = format!(
        "{{\"lm\":\"{}\",\"n\":{},\"tokens\":{},\"distinct\":{},\"windows\":{},\"restarts\":{},\"iters\":{},\"t0\":{},\"ent\":{},\"best\":{{\"score\":{:.5},\"ngram\":{:.5},\"key\":\"{}\",\"plaintext\":\"{}\"}},\"runs\":[{}]}}",
        lm_path.replace('\\', "/"),
        lm.n,
        pr.ct.len(),
        pr.k,
        pr.windows,
        restarts,
        iters,
        t0,
        ent_w,
        best.score,
        best.ngram,
        key_str,
        best_pt.iter().collect::<String>(),
        runs
    );
    if out_path.is_empty() {
        println!("{}", json);
    } else {
        fs::write(&out_path, json).expect("write out");
    }
}