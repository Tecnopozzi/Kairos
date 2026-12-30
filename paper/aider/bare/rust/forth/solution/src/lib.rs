use std::collections::HashMap;

pub type Value = i32;
pub type Result = std::result::Result<(), Error>;

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    DivisionByZero,
    StackUnderflow,
    UnknownWord,
    InvalidWord,
}

#[derive(Clone)]
enum Op {
    Num(Value),
    Add,
    Sub,
    Mul,
    Div,
    Dup,
    Drop,
    Swap,
    Over,
}

pub struct Forth {
    stack: Vec<Value>,
    dict: HashMap<String, Vec<Op>>,
}

impl Forth {
    pub fn new() -> Forth {
        Forth {
            stack: Vec::new(),
            dict: HashMap::new(),
        }
    }

    pub fn stack(&self) -> &[Value] {
        &self.stack
    }

    pub fn eval(&mut self, input: &str) -> Result {
        let tokens = Self::tokenize(input);
        let mut i = 0;
        while i < tokens.len() {
            let token = &tokens[i];
            let upper = token.to_uppercase();

            if upper == ":" {
                // Start of a definition
                i += 1;
                if i >= tokens.len() {
                    return Err(Error::InvalidWord);
                }
                let word_name = tokens[i].to_uppercase();
                
                // Check if word name is a number
                if word_name.parse::<i32>().is_ok() {
                    return Err(Error::InvalidWord);
                }

                i += 1;
                let mut ops = Vec::new();
                while i < tokens.len() && tokens[i] != ";" {
                    let t = &tokens[i];
                    let u = t.to_uppercase();
                    
                    if u == ":" {
                        return Err(Error::InvalidWord);
                    }

                    let resolved_ops = Self::resolve_ops(t, &self.dict)?;
                    ops.extend(resolved_ops);
                    i += 1;
                }
                
                if i >= tokens.len() {
                    return Err(Error::InvalidWord);
                }
                
                // Store the definition
                self.dict.insert(word_name, ops);
                i += 1; // Skip ";"
            } else {
                // Execute command
                let resolved_ops = Self::resolve_ops(token, &self.dict)?;
                for op in resolved_ops {
                    Self::execute_op(&mut self.stack, op)?;
                }
                i += 1;
            }
        }
        Ok(())
    }

    fn tokenize(input: &str) -> Vec<String> {
        input
            .split_whitespace()
            .map(|s| s.to_string())
            .collect()
    }

    fn resolve_ops<'a>(token: &str, dict: &HashMap<String, Vec<Op>>) -> std::result::Result<Vec<Op>, Error> {
        // Check if it's a number
        if let Ok(n) = token.parse::<i32>() {
            return Ok(vec![Op::Num(n)]);
        }

        let upper = token.to_uppercase();
        
        // Check dictionary first
        if let Some(ops) = dict.get(&upper) {
            return Ok(ops.clone());
        }

        // Check built-ins
        match upper.as_str() {
            "+" => Ok(vec![Op::Add]),
            "-" => Ok(vec![Op::Sub]),
            "*" => Ok(vec![Op::Mul]),
            "/" => Ok(vec![Op::Div]),
            "DUP" => Ok(vec![Op::Dup]),
            "DROP" => Ok(vec![Op::Drop]),
            "SWAP" => Ok(vec![Op::Swap]),
            "OVER" => Ok(vec![Op::Over]),
            _ => Err(Error::UnknownWord),
        }
    }

    fn execute_op(stack: &mut Vec<Value>, op: Op) -> Result {
        match op {
            Op::Num(n) => {
                stack.push(n);
            }
            Op::Add => {
                let b = stack.pop().ok_or(Error::StackUnderflow)?;
                let a = stack.pop().ok_or(Error::StackUnderflow)?;
                stack.push(a + b);
            }
            Op::Sub => {
                let b = stack.pop().ok_or(Error::StackUnderflow)?;
                let a = stack.pop().ok_or(Error::StackUnderflow)?;
                stack.push(a - b);
            }
            Op::Mul => {
                let b = stack.pop().ok_or(Error::StackUnderflow)?;
                let a = stack.pop().ok_or(Error::StackUnderflow)?;
                stack.push(a * b);
            }
            Op::Div => {
                let b = stack.pop().ok_or(Error::StackUnderflow)?;
                let a = stack.pop().ok_or(Error::StackUnderflow)?;
                if b == 0 {
                    return Err(Error::DivisionByZero);
                }
                stack.push(a / b);
            }
            Op::Dup => {
                let val = stack.pop().ok_or(Error::StackUnderflow)?;
                stack.push(val);
                stack.push(val);
            }
            Op::Drop => {
                stack.pop().ok_or(Error::StackUnderflow)?;
            }
            Op::Swap => {
                let b = stack.pop().ok_or(Error::StackUnderflow)?;
                let a = stack.pop().ok_or(Error::StackUnderflow)?;
                stack.push(b);
                stack.push(a);
            }
            Op::Over => {
                let len = stack.len();
                if len < 2 {
                    return Err(Error::StackUnderflow);
                }
                let val = stack[len - 2];
                stack.push(val);
            }
        }
        Ok(())
    }
}
