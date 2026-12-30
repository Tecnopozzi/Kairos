use std::cell::RefCell;
use std::collections::HashSet;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::SystemTime;

thread_local! {
    static USED_NAMES: RefCell<HashSet<String>> = RefCell::new(HashSet::new());
}

static NAME_COUNTER: AtomicU64 = AtomicU64::new(0);

pub struct Robot {
    name: Option<String>,
}

impl Robot {
    pub fn new() -> Self {
        let mut robot = Robot { name: None };
        robot.generate_name();
        robot
    }

    pub fn name(&self) -> &str {
        self.name.as_deref().unwrap_or("")
    }

    pub fn reset_name(&mut self) {
        self.generate_name();
    }
}

impl Robot {
    fn generate_name(&mut self) {
        loop {
            // Simple PRNG using a counter and some mixing to make it look random
            // This ensures uniqueness via the counter and HashSet check
            let counter = NAME_COUNTER.fetch_add(1, Ordering::Relaxed);
            
            // Use the counter to generate a pseudo-random looking name
            // Format: 2 uppercase letters, 3 digits
            // We can use parts of the counter to generate letters and digits
            
            let seed = counter ^ (SystemTime::now().duration_since(SystemTime::UNIX_EPOCH).unwrap_or_default().as_nanos() as u64);
            
            let c1 = (b'A' + (seed as u8 % 26)) as char;
            let c2 = (b'A' + ((seed >> 8) as u8 % 26)) as char;
            let d1 = ((seed >> 16) % 10) as u8;
            let d2 = ((seed >> 24) % 10) as u8;
            let d3 = ((seed >> 32) % 10) as u8;
            
            let new_name = format!("{}{}{}{}{}", c1, c2, d1, d2, d3);
            
            if USED_NAMES.with(|names| {
                let mut names_borrow = names.borrow_mut();
                if names_borrow.contains(&new_name) {
                    false
                } else {
                    names_borrow.insert(new_name);
                    true
                }
            }) {
                self.name = Some(new_name);
                return;
            }
        }
    }
}
