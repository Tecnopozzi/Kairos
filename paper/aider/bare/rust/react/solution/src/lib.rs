/// `InputCellId` is a unique identifier for an input cell.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct InputCellId(pub u32);
/// `ComputeCellId` is a unique identifier for a compute cell.
/// Values of type `InputCellId` and `ComputeCellId` should not be mutually assignable,
/// demonstrated by the following tests:
///
/// ```compile_fail
/// let mut r = react::Reactor::new();
/// let input: react::ComputeCellId = r.create_input(111);
/// ```
///
/// ```compile_fail
/// let mut r = react::Reactor::new();
/// let input = r.create_input(111);
/// let compute: react::InputCellId = r.create_compute(&[react::CellId::Input(input)], |_| 222).unwrap();
/// ```
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct ComputeCellId(pub u32);
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct CallbackId(pub u32);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CellId {
    Input(InputCellId),
    Compute(ComputeCellId),
}

#[derive(Debug, PartialEq, Eq)]
pub enum RemoveCallbackError {
    NonexistentCell,
    NonexistentCallback,
}

use std::cell::RefCell;
use std::collections::HashMap;
use std::rc::Rc;

struct InputCell<T> {
    value: T,
}

struct ComputeCell<T> {
    dependencies: Vec<CellId>,
    compute_func: Box<dyn Fn(&[T]) -> T>,
    current_value: T,
    callbacks: Vec<(CallbackId, Rc<RefCell<dyn FnMut(T)>>)>,
}

pub struct Reactor<T> {
    input_cells: HashMap<InputCellId, InputCell<T>>,
    compute_cells: HashMap<ComputeCellId, ComputeCell<T>>,
    next_input_id: u32,
    next_compute_id: u32,
    next_callback_id: u32,
}

// You are guaranteed that Reactor will only be tested against types that are Copy + PartialEq.
impl<T: Copy + PartialEq> Reactor<T> {
    pub fn new() -> Self {
        Reactor {
            input_cells: HashMap::new(),
            compute_cells: HashMap::new(),
            next_input_id: 0,
            next_compute_id: 0,
            next_callback_id: 0,
        }
    }

    // Creates an input cell with the specified initial value, returning its ID.
    pub fn create_input(&mut self, initial: T) -> InputCellId {
        let id = InputCellId(self.next_input_id);
        self.next_input_id += 1;
        self.input_cells.insert(id, InputCell { value: initial });
        id
    }

    // Creates a compute cell with the specified dependencies and compute function.
    // The compute function is expected to take in its arguments in the same order as specified in
    // `dependencies`.
    // You do not need to reject compute functions that expect more arguments than there are
    // dependencies (how would you check for this, anyway?).
    //
    // If any dependency doesn't exist, returns an Err with that nonexistent dependency.
    // (If multiple dependencies do not exist, exactly which one is returned is not defined and
    // will not be tested)
    //
    // Notice that there is no way to *remove* a cell.
    // This means that you may assume, without checking, that if the dependencies exist at creation
    // time they will continue to exist as long as the Reactor exists.
    pub fn create_compute<F: Fn(&[T]) -> T>(
        &mut self,
        dependencies: &[CellId],
        compute_func: F,
    ) -> Result<ComputeCellId, CellId> {
        // Check dependencies exist
        for dep in dependencies {
            match dep {
                CellId::Input(id) => {
                    if !self.input_cells.contains_key(id) {
                        return Err(*dep);
                    }
                }
                CellId::Compute(id) => {
                    if !self.compute_cells.contains_key(id) {
                        return Err(*dep);
                    }
                }
            }
        }

        // Compute initial value
        let dep_values: Vec<T> = dependencies
            .iter()
            .map(|dep| self.value(*dep).unwrap())
            .collect();
        let initial_value = compute_func(&dep_values);

        let id = ComputeCellId(self.next_compute_id);
        self.next_compute_id += 1;

        self.compute_cells.insert(
            id,
            ComputeCell {
                dependencies: dependencies.to_vec(),
                compute_func: Box::new(compute_func),
                current_value: initial_value,
                callbacks: Vec::new(),
            },
        );

        Ok(id)
    }

    // Retrieves the current value of the cell, or None if the cell does not exist.
    //
    // You may wonder whether it is possible to implement `get(&self, id: CellId) -> Option<&Cell>`
    // and have a `value(&self)` method on `Cell`.
    //
    // It turns out this introduces a significant amount of extra complexity to this exercise.
    // We chose not to cover this here, since this exercise is probably enough work as-is.
    pub fn value(&self, id: CellId) -> Option<T> {
        match id {
            CellId::Input(input_id) => self.input_cells.get(&input_id).map(|cell| cell.value),
            CellId::Compute(compute_id) => {
                self.compute_cells.get(&compute_id).map(|cell| cell.current_value)
            }
        }
    }

    // Sets the value of the specified input cell.
    //
    // Returns false if the cell does not exist.
    //
    // Similarly, you may wonder about `get_mut(&mut self, id: CellId) -> Option<&mut Cell>`, with
    // a `set_value(&mut self, new_value: T)` method on `Cell`.
    //
    // As before, that turned out to add too much extra complexity.
    pub fn set_value(&mut self, id: InputCellId, new_value: T) -> bool {
        if !self.input_cells.contains_key(&id) {
            return false;
        }

        let old_value = self.input_cells.get(&id).unwrap().value;
        if old_value == new_value {
            return true;
        }

        self.input_cells.get_mut(&id).unwrap().value = new_value;

        self.propagate();
        true
    }

    // Adds a callback to the specified compute cell.
    //
    // Returns the ID of the just-added callback, or None if the cell doesn't exist.
    //
    // Callbacks on input cells will not be tested.
    //
    // The semantics of callbacks (as will be tested):
    // For a single set_value call, each compute cell's callbacks should each be called:
    // * Zero times if the compute cell's value did not change as a result of the set_value call.
    // * Exactly once if the compute cell's value changed as a result of the set_value call.
    //   The value passed to the callback should be the final value of the compute cell after the
    //   set_value call.
    pub fn add_callback<F: FnMut(T)>(
        &mut self,
        id: ComputeCellId,
        callback: F,
    ) -> Option<CallbackId> {
        if !self.compute_cells.contains_key(&id) {
            return None;
        }

        let callback_id = CallbackId(self.next_callback_id);
        self.next_callback_id += 1;

        let rc_callback = Rc::new(RefCell::new(callback));
        
        self.compute_cells.get_mut(&id).unwrap().callbacks.push((
            callback_id,
            rc_callback.clone(),
        ));

        Some(callback_id)
    }

    // Removes the specified callback, using an ID returned from add_callback.
    //
    // Returns an Err if either the cell or callback does not exist.
    //
    // A removed callback should no longer be called.
    pub fn remove_callback(
        &mut self,
        cell: ComputeCellId,
        callback: CallbackId,
    ) -> Result<(), RemoveCallbackError> {
        let cell_opt = self.compute_cells.get_mut(&cell);
        if cell_opt.is_none() {
            return Err(RemoveCallbackError::NonexistentCell);
        }

        let cell = cell_opt.unwrap();
        let initial_len = cell.callbacks.len();
        cell.callbacks.retain(|(id, _)| *id != callback);

        if cell.callbacks.len() == initial_len {
            return Err(RemoveCallbackError::NonexistentCallback);
        }

        Ok(())
    }

    fn propagate(&mut self) {
        // Propagate values until stable
        let mut changed = true;
        let mut changed_cells: Vec<ComputeCellId> = Vec::new();
        
        while changed {
            changed = false;
            let compute_ids: Vec<ComputeCellId> = self.compute_cells.keys().cloned().collect();
            for cid in compute_ids {
                let cell = self.compute_cells.get(&cid).unwrap();
                let dep_values: Vec<T> = cell
                    .dependencies
                    .iter()
                    .map(|dep| self.value(*dep).unwrap())
                    .collect();
                
                let new_value = (cell.compute_func)(&dep_values);
                
                if new_value != cell.current_value {
                    self.compute_cells.get_mut(&cid).unwrap().current_value = new_value;
                    changed = true;
                    if !changed_cells.contains(&cid) {
                        changed_cells.push(cid);
                    }
                }
            }
        }

        // Fire callbacks for cells that changed
        for cid in changed_cells {
            let callbacks_to_fire: Vec<Rc<RefCell<dyn FnMut(T)>>> = {
                let cell = self.compute_cells.get(&cid).unwrap();
                cell.callbacks.iter().map(|(_, cb)| cb.clone()).collect()
            };
            
            let final_value = self.value(CellId::Compute(cid)).unwrap();
            
            for cb in callbacks_to_fire {
                cb.borrow_mut()(final_value);
            }
        }
    }
}
