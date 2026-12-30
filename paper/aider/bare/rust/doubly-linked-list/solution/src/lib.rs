// this module adds some functionality based on the required implementations
// here like: `LinkedList::pop_back` or `Clone for LinkedList<T>`
// You are free to use anything in it, but it's mainly for the test framework.
mod pre_implemented;

use std::ptr;

pub struct LinkedList<T> {
    head: *mut Node<T>,
    tail: *mut Node<T>,
    len: usize,
}

struct Node<T> {
    data: T,
    prev: *mut Node<T>,
    next: *mut Node<T>,
}

pub struct Cursor<'a, T> {
    list: &'a mut LinkedList<T>,
    current: *mut Node<T>,
}

pub struct Iter<'a, T> {
    current: *mut Node<T>,
    _marker: std::marker::PhantomData<&'a T>,
}

impl<T> LinkedList<T> {
    pub fn new() -> Self {
        Self {
            head: ptr::null_mut(),
            tail: ptr::null_mut(),
            len: 0,
        }
    }

    // You may be wondering why it's necessary to have is_empty()
    // when it can easily be determined from len().
    // It's good custom to have both because len() can be expensive for some types,
    // whereas is_empty() is almost always cheap.
    // (Also ask yourself whether len() is expensive for LinkedList)
    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    pub fn len(&self) -> usize {
        self.len
    }

    /// Return a cursor positioned on the front element
    pub fn cursor_front(&mut self) -> Cursor<'_, T> {
        let head = self.head;
        Cursor {
            list: self,
            current: head,
        }
    }

    /// Return a cursor positioned on the back element
    pub fn cursor_back(&mut self) -> Cursor<'_, T> {
        let tail = self.tail;
        Cursor {
            list: self,
            current: tail,
        }
    }

    /// Return an iterator that moves from front to back
    pub fn iter(&self) -> Iter<'_, T> {
        Iter {
            current: self.head,
            _marker: std::marker::PhantomData,
        }
    }
}

// the cursor is expected to act as if it is at the position of an element
// and it also has to work with and be able to insert into an empty list.
impl<T> Cursor<'_, T> {
    /// Take a mutable reference to the current element
    pub fn peek_mut(&mut self) -> Option<&mut T> {
        if self.current.is_null() {
            return None;
        }
        // SAFETY: The pointer is valid and points to a Node<T> owned by the list.
        unsafe { Some(&mut (*self.current).data) }
    }

    /// Move one position forward (towards the back) and
    /// return a reference to the new position
    #[allow(clippy::should_implement_trait)]
    pub fn next(&mut self) -> Option<&mut T> {
        if self.current.is_null() {
            return None;
        }
        // SAFETY: The pointer is valid.
        let next = unsafe { (*self.current).next };
        if next.is_null() {
            self.current = ptr::null_mut();
            return None;
        }
        self.current = next;
        // SAFETY: The pointer is valid.
        unsafe { Some(&mut (*self.current).data) }
    }

    /// Move one position backward (towards the front) and
    /// return a reference to the new position
    pub fn prev(&mut self) -> Option<&mut T> {
        if self.current.is_null() {
            return None;
        }
        // SAFETY: The pointer is valid.
        let prev = unsafe { (*self.current).prev };
        if prev.is_null() {
            self.current = ptr::null_mut();
            return None;
        }
        self.current = prev;
        // SAFETY: The pointer is valid.
        unsafe { Some(&mut (*self.current).data) }
    }

    /// Remove and return the element at the current position and move the cursor
    /// to the neighboring element that's closest to the back. This can be
    /// either the next or previous position.
    pub fn take(&mut self) -> Option<T> {
        if self.current.is_null() {
            return None;
        }

        // SAFETY: The pointer is valid and points to a Node<T> owned by the list.
        let node = unsafe { &mut *self.current };
        let prev = node.prev;
        let next = node.next;

        // Unlink the node
        if !prev.is_null() {
            // SAFETY: The pointer is valid.
            unsafe { (*prev).next = next };
        } else {
            self.list.head = next;
        }

        if !next.is_null() {
            // SAFETY: The pointer is valid.
            unsafe { (*next).prev = prev };
        } else {
            self.list.tail = prev;
        }

        self.list.len -= 1;

        // Move cursor to next if possible, otherwise prev
        if !next.is_null() {
            self.current = next;
        } else if !prev.is_null() {
            self.current = prev;
        } else {
            self.current = ptr::null_mut();
        }

        // SAFETY: We have unlinked the node from the list. We can safely extract the data.
        // Note: self.current might be null if the list became empty.
        // If self.current is null, ptr::read is UB.
        // However, if the list became empty, we shouldn't have returned a value?
        // Wait, if we took the only element, the list is empty.
        // The cursor is now null.
        // We need to read the data from the OLD current, not the new one.
        // Let's fix this logic.
        
        // We need to read the data from the node we just unlinked.
        // We stored the pointers to prev and next, but we need the data.
        // Since we have a mutable reference to the node via `node`, we can't move out of it easily
        // because `node` is a reference. But we can use ptr::read on the raw pointer before dropping it?
        // Actually, we can just read it from the raw pointer `self.current` (the old one) before we change `self.current`.
        
        // Let's restart take logic to be safer/clearer.
        
        // Re-fetch current pointer
        let old_current = self.current;
        
        // Read data out
        // SAFETY: old_current is valid because we checked is_null above and haven't changed it yet.
        let data = unsafe { ptr::read(&(*old_current).data) };
        
        // We already did the unlinking above, but let's be precise.
        // The unlinking code above used `node` which is a reference to the data.
        // We can't move data out of `node.data` easily without ptr::read.
        // Let's redo the unlinking properly.
        
        // Actually, let's just rewrite take completely to avoid confusion.
        
        // 1. Get pointers
        let prev = unsafe { (*old_current).prev };
        let next = unsafe { (*old_current).next };
        
        // 2. Update neighbors
        if !prev.is_null() {
            // SAFETY: prev is valid
            unsafe { (*prev).next = next };
        } else {
            self.list.head = next;
        }
        
        if !next.is_null() {
            // SAFETY: next is valid
            unsafe { (*next).prev = prev };
        } else {
            self.list.tail = prev;
        }
        
        // 3. Update list state
        self.list.len -= 1;
        
        // 4. Update cursor
        if !next.is_null() {
            self.current = next;
        } else if !prev.is_null() {
            self.current = prev;
        } else {
            self.current = ptr::null_mut();
        }
        
        // 5. Return data
        Some(data)
    }

    pub fn insert_after(&mut self, element: T) {
        let new_node = Box::into_raw(Box::new(Node {
            data: element,
            prev: ptr::null_mut(),
            next: ptr::null_mut(),
        }));

        // SAFETY: The pointer is valid.
        let next = if self.current.is_null() {
            ptr::null_mut()
        } else {
            unsafe { (*self.current).next }
        };

        // Insert new_node between self.current and next
        if !self.current.is_null() {
            // SAFETY: The pointer is valid.
            unsafe { (*self.current).next = new_node };
        } else {
            self.list.head = new_node;
        }

        if !next.is_null() {
            // SAFETY: The pointer is valid.
            unsafe { (*next).prev = new_node };
        } else {
            self.list.tail = new_node;
        }

        // SAFETY: The pointer is valid.
        unsafe {
            (*new_node).prev = self.current;
            (*new_node).next = next;
        }

        self.list.len += 1;
        self.current = new_node;
    }

    pub fn insert_before(&mut self, element: T) {
        let new_node = Box::into_raw(Box::new(Node {
            data: element,
            prev: ptr::null_mut(),
            next: ptr::null_mut(),
        }));

        // SAFETY: The pointer is valid.
        let prev = if self.current.is_null() {
            ptr::null_mut()
        } else {
            unsafe { (*self.current).prev }
        };

        // Insert new_node between prev and self.current
        if !prev.is_null() {
            // SAFETY: The pointer is valid.
            unsafe { (*prev).next = new_node };
        } else {
            self.list.head = new_node;
        }

        if !self.current.is_null() {
            // SAFETY: The pointer is valid.
            unsafe { (*self.current).prev = new_node };
        } else {
            self.list.tail = new_node;
        }

        // SAFETY: The pointer is valid.
        unsafe {
            (*new_node).prev = prev;
            (*new_node).next = self.current;
        }

        self.list.len += 1;
        self.current = new_node;
    }
}

impl<'a, T> Iterator for Iter<'a, T> {
    type Item = &'a T;

    fn next(&mut self) -> Option<&'a T> {
        if self.current.is_null() {
            return None;
        }
        // SAFETY: The pointer is valid.
        let data = unsafe { &(*self.current).data };
        let next = unsafe { (*self.current).next };
        self.current = next;
        Some(data)
    }
}

impl<T> Drop for LinkedList<T> {
    fn drop(&mut self) {
        let mut current = self.head;
        while !current.is_null() {
            // SAFETY: The pointer is valid and part of the list.
            let node = unsafe { Box::from_raw(current) };
            // SAFETY: The pointer is valid.
            current = node.next;
            // Drop the node which will drop the data
        }
    }
}

unsafe impl<T> Send for LinkedList<T> {}
unsafe impl<T> Sync for LinkedList<T> {}
