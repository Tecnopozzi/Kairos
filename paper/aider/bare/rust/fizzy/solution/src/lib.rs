use std::fmt::Display;

/// A Matcher is a single rule of fizzbuzz: given a function on T, should
/// a word be substituted in? If yes, which word?
pub struct Matcher<T> {
    predicate: Box<dyn Fn(&T) -> bool>,
    substitution: String,
    _phantom: std::marker::PhantomData<T>,
}

impl<T> Matcher<T> {
    pub fn new<F, S>(matcher: F, subs: S) -> Matcher<T>
    where
        F: Fn(&T) -> bool + 'static,
        S: Into<String> + 'static,
    {
        Matcher {
            predicate: Box::new(matcher),
            substitution: subs.into(),
            _phantom: std::marker::PhantomData,
        }
    }
}

/// A Fizzy is a set of matchers, which may be applied to an iterator.
///
/// Strictly speaking, it's usually more idiomatic to use `iter.map()` than to
/// consume an iterator with an `apply` method. Given a Fizzy instance, it's
/// pretty straightforward to construct a closure which applies it to all
/// elements of the iterator. However, we're using the `apply` pattern
/// here because it's a simpler interface for students to implement.
///
/// Also, it's a good excuse to try out using impl trait.
pub struct Fizzy<T> {
    matchers: Vec<Matcher<T>>,
    _phantom: std::marker::PhantomData<T>,
}

impl<T> Fizzy<T> {
    pub fn new() -> Self {
        Fizzy {
            matchers: Vec::new(),
            _phantom: std::marker::PhantomData,
        }
    }

    // feel free to change the signature to `mut self` if you like
    #[must_use]
    pub fn add_matcher(mut self, matcher: Matcher<T>) -> Self {
        self.matchers.push(matcher);
        self
    }

    /// map this fizzy onto every element of an iterator, returning a new iterator
    pub fn apply<I>(self, iter: I) -> impl Iterator<Item = String>
    where
        I: Iterator<Item = T>,
        T: Clone + Display,
    {
        iter.map(move |item| {
            let mut substitution = String::new();
            let mut matched = false;
            for matcher in &self.matchers {
                if (matcher.predicate)(&item) {
                    substitution.push_str(&matcher.substitution);
                    matched = true;
                }
            }
            if !matched {
                substitution.push_str(&item.to_string());
            }
            substitution
        })
    }
}

/// convenience function: return a Fizzy which applies the standard fizz-buzz rules
pub fn fizz_buzz<T>() -> Fizzy<T>
where
    T: Clone + PartialOrd + std::ops::Rem<Output = T> + From<u8> + Display,
{
    let mut fizzy = Fizzy::new();

    // Divisible by 3
    fizzy = fizzy.add_matcher(Matcher::new(
        |n: &T| {
            let three: T = From::from(3u8);
            *n % three == From::from(0u8)
        },
        "fizz",
    ));

    // Divisible by 5
    fizzy = fizzy.add_matcher(Matcher::new(
        |n: &T| {
            let five: T = From::from(5u8);
            *n % five == From::from(0u8)
        },
        "buzz",
    ));

    fizzy
}
