use std::collections::HashMap;
use std::thread;

pub fn frequency(input: &[&str], worker_count: usize) -> HashMap<char, usize> {
    let mut handles = vec![];
    let chunks: Vec<&str> = input.to_vec();
    let chunk_size = if worker_count == 0 {
        1
    } else {
        (chunks.len() as f64 / worker_count as f64).ceil() as usize
    };

    if chunk_size == 0 {
        return HashMap::new();
    }

    for chunk in chunks.chunks(chunk_size) {
        let chunk: Vec<&str> = chunk.to_vec();
        handles.push(thread::spawn(move || {
            let mut map = HashMap::new();
            for &s in &chunk {
                for c in s.chars() {
                    if c.is_alphabetic() {
                        let count = map.entry(c.to_ascii_lowercase()).or_insert(0);
                        *count += 1;
                    }
                }
            }
            map
        }));
    }

    let mut final_map = HashMap::new();
    for handle in handles {
        let map = handle.join().unwrap();
        for (c, count) in map {
            let val = final_map.entry(c).or_insert(0);
            *val += count;
        }
    }
    final_map
}
