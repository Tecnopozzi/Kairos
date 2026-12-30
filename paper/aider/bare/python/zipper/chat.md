
# aider chat started at 2026-11-19 15:25:26

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added zipper.py to the chat.  

#### # Instructions  
####   
#### Creating a zipper for a binary tree.  
####   
#### [Zippers][zipper] are a purely functional way of navigating within a data structure and manipulating it.  
#### They essentially contain a data structure and a pointer into that data structure (called the focus).  
####   
#### For example given a rose tree (where each node contains a value and a list of child nodes) a zipper might support these operations:  
####   
#### - `from_tree` (get a zipper out of a rose tree, the focus is on the root node)  
#### - `to_tree` (get the rose tree out of the zipper)  
#### - `value` (get the value of the focus node)  
#### - `prev` (move the focus to the previous child of the same parent,  
####   returns a new zipper)  
#### - `next` (move the focus to the next child of the same parent, returns a  
####   new zipper)  
#### - `up` (move the focus to the parent, returns a new zipper)  
#### - `set_value` (set the value of the focus node, returns a new zipper)  
#### - `insert_before` (insert a new subtree before the focus node, it  
####   becomes the `prev` of the focus node, returns a new zipper)  
#### - `insert_after` (insert a new subtree after the focus node, it becomes  
####   the `next` of the focus node, returns a new zipper)  
#### - `delete` (removes the focus node and all subtrees, focus moves to the  
####   `next` node if possible otherwise to the `prev` node if possible,  
####   otherwise to the parent node, returns a new zipper)  
####   
#### [zipper]: https://en.wikipedia.org/wiki/Zipper_%28data_structure%29  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: zipper.py  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

To implement the `Zipper` class for navigating and manipulating a binary tree, I will replace the placeholder methods in `zipper.py` with a complete implementation.

The implementation involves:
1.  Defining a `Zipper` class that holds the current `focus` (node) and a `path` (list of steps taken to reach the focus).
2.  Implementing `from_tree` as a class method to create a zipper from a root node.
3.  Implementing navigation methods (`left`, `right`, `up`) which return new `Zipper` instances with updated paths.
4.  Implementing mutation methods (`set_value`, `set_left`, `set_right`) which return new `Zipper` instances with updated node values/children, ensuring immutability by creating new node structures.
5.  Implementing `value` to get the current node's value.
6.  Implementing `to_tree` to reconstruct the original tree structure from the focus and the path.

Here is the updated file:

zipper.py
```python
class Zipper:
    def __init__(self, focus, path=None):
        self.focus = focus
        self.path = path or []

    @staticmethod
    def from_tree(tree):
        return Zipper(tree)

    def value(self):
        return self.focus['value']

    def set_value(self, new_value):
        new_focus = dict(self.focus)
        new_focus['value'] = new_value
        return Zipper(new_focus, self.path)

    def left(self):
        if self.focus['left'] is None:
            return None
        new_path = self.path + [('left', self.focus)]
        return Zipper(self.focus['left'], new_path)

    def set_left(self, new_left):
        new_focus = dict(self.focus)
        new_focus['left'] = new_left
        return Zipper(new_focus, self.path)

    def right(self):
        if self.focus['right'] is None:
            return None
        new_path = self.path + [('right', self.focus)]
        return Zipper(self.focus['right'], new_path)

    def set_right(self, new_right):
        new_focus = dict(self.focus)
        new_focus['right'] = new_right
        return Zipper(new_focus, self.path)

    def up(self):
        if not self.path:
            return None
        parent_step, parent_focus = self.path[-1]
        return Zipper(parent_focus, self.path[:-1])

    def to_tree(self):
        if not self.path:
            return self.focus
        zipper = self
        while zipper.path:
            zipper = zipper.up()
        return zipper.focus
```

> Tokens: 1.2k sent, 594 received.  
> Applied edit to zipper.py  
```
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-9.0.2, pluggy-1.6.0
rootdir: zipper
plugins: cov-7.0.0, env-1.6.0, anyio-4.12.1
collected 14 items

zipper_test.py .....FF.FFF...                                            [100%]

=================================== FAILURES ===================================
______________________ ZipperTest.test_set_left_with_leaf ______________________

self = <zipper_test.ZipperTest testMethod=test_set_left_with_leaf>

    def test_set_left_with_leaf(self):
        initial = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        expected = {
            "value": 1,
            "left": {
                "value": 2,
                "left": {"value": 5, "left": None, "right": None},
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        zipper = Zipper.from_tree(initial)
        result = (
            zipper.left().set_left({"value": 5, "left": None, "right": None}).to_tree()
        )
>       self.assertEqual(result, expected)
E       AssertionError: {'val[32 chars]ft': None, 'right': {'value': 3, 'left': None,[64 chars]one}} != {'val[32 chars]ft': {'value': 5, 'left': None, 'right': None}[101 chars]one}}
E       - {'left': {'left': None,
E       + {'left': {'left': {'left': None, 'right': None, 'value': 5},
E                   'right': {'left': None, 'right': None, 'value': 3},
E                   'value': 2},
E          'right': {'left': None, 'right': None, 'value': 4},
E          'value': 1}

zipper_test.py:213: AssertionError
_____________________ ZipperTest.test_set_right_with_null ______________________

self = <zipper_test.ZipperTest testMethod=test_set_right_with_null>

    def test_set_right_with_null(self):
        initial = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        expected = {
            "value": 1,
            "left": {"value": 2, "left": None, "right": None},
            "right": {"value": 4, "left": None, "right": None},
        }
    
        zipper = Zipper.from_tree(initial)
        result = zipper.left().set_right(None).to_tree()
>       self.assertEqual(result, expected)
E       AssertionError: {'val[47 chars]ht': {'value': 3, 'left': None, 'right': None}[49 chars]one}} != {'val[47 chars]ht': None}, 'right': {'value': 4, 'left': None, 'right': None}}
E       + {'left': {'left': None, 'right': None, 'value': 2},
E       - {'left': {'left': None,
E       -           'right': {'left': None, 'right': None, 'value': 3},
E       -           'value': 2},
E          'right': {'left': None, 'right': None, 'value': 4},
E          'value': 1}

zipper_test.py:234: AssertionError
__________________________ ZipperTest.test_set_value ___________________________

self = <zipper_test.ZipperTest testMethod=test_set_value>

    def test_set_value(self):
        initial = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        expected = {
            "value": 1,
            "left": {
                "value": 5,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        zipper = Zipper.from_tree(initial)
        result = zipper.left().set_value(5).to_tree()
>       self.assertEqual(result, expected)
E       AssertionError: {'val[21 chars]ue': 2, 'left': None, 'right': {'value': 3, 'l[75 chars]one}} != {'val[21 chars]ue': 5, 'left': None, 'right': {'value': 3, 'l[75 chars]one}}
E         {'left': {'left': None,
E                   'right': {'left': None, 'right': None, 'value': 3},
E       -           'value': 2},
E       ?                    ^
E       
E       +           'value': 5},
E       ?                    ^
E       
E          'right': {'left': None, 'right': None, 'value': 4},
E          'value': 1}

zipper_test.py:161: AssertionError
________________ ZipperTest.test_set_value_after_traversing_up _________________

self = <zipper_test.ZipperTest testMethod=test_set_value_after_traversing_up>

    def test_set_value_after_traversing_up(self):
        initial = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        expected = {
            "value": 1,
            "left": {
                "value": 5,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        zipper = Zipper.from_tree(initial)
        result = zipper.left().right().up().set_value(5).to_tree()
>       self.assertEqual(result, expected)
E       AssertionError: {'val[21 chars]ue': 2, 'left': None, 'right': {'value': 3, 'l[75 chars]one}} != {'val[21 chars]ue': 5, 'left': None, 'right': {'value': 3, 'l[75 chars]one}}
E         {'left': {'left': None,
E                   'right': {'left': None, 'right': None, 'value': 3},
E       -           'value': 2},
E       ?                    ^
E       
E       +           'value': 5},
E       ?                    ^
E       
E          'right': {'left': None, 'right': None, 'value': 4},
E          'value': 1}

zipper_test.py:186: AssertionError
___________________ ZipperTest.test_set_value_on_deep_focus ____________________

self = <zipper_test.ZipperTest testMethod=test_set_value_on_deep_focus>

    def test_set_value_on_deep_focus(self):
        initial = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        expected = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 5, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        zipper = Zipper.from_tree(initial)
        result = zipper.left().right().set_value(5).to_tree()
>       self.assertEqual(result, expected)
E       AssertionError: {'val[57 chars]ue': 3, 'left': None, 'right': None}}, 'right'[39 chars]one}} != {'val[57 chars]ue': 5, 'left': None, 'right': None}}, 'right'[39 chars]one}}
E         {'left': {'left': None,
E       -           'right': {'left': None, 'right': None, 'value': 3},
E       ?                                                           ^
E       
E       +           'right': {'left': None, 'right': None, 'value': 5},
E       ?                                                           ^
E       
E                   'value': 2},
E          'right': {'left': None, 'right': None, 'value': 4},
E          'value': 1}

zipper_test.py:294: AssertionError
=========================== short test summary info ============================
FAILED zipper_test.py::ZipperTest::test_set_left_with_leaf - AssertionError: ...
FAILED zipper_test.py::ZipperTest::test_set_right_with_null - AssertionError:...
FAILED zipper_test.py::ZipperTest::test_set_value - AssertionError: {'val[21 ...
FAILED zipper_test.py::ZipperTest::test_set_value_after_traversing_up - Asser...
FAILED zipper_test.py::ZipperTest::test_set_value_on_deep_focus - AssertionEr...
========================= 5 failed, 9 passed  ==========================

```
#### ============================= test session starts ==============================  
#### platform linux -- Python 3.11.18, pytest-9.0.2, pluggy-1.6.0  
#### rootdir: zipper  
#### plugins: cov-7.0.0, env-1.6.0, anyio-4.12.1  
#### collected 14 items  
####   
#### zipper_test.py .....FF.FFF...                                            [100%]  
####   
#### =================================== FAILURES ===================================  
#### ______________________ ZipperTest.test_set_left_with_leaf ______________________  
####   
#### self = <zipper_test.ZipperTest testMethod=test_set_left_with_leaf>  
####   
####     def test_set_left_with_leaf(self):  
####         initial = {  
####             "value": 1,  
####             "left": {  
####                 "value": 2,  
####                 "left": None,  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         expected = {  
####             "value": 1,  
####             "left": {  
####                 "value": 2,  
####                 "left": {"value": 5, "left": None, "right": None},  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         zipper = Zipper.from_tree(initial)  
####         result = (  
####             zipper.left().set_left({"value": 5, "left": None, "right": None}).to_tree()  
####         )  
#### >       self.assertEqual(result, expected)  
#### E       AssertionError: {'val[32 chars]ft': None, 'right': {'value': 3, 'left': None,[64 chars]one}} != {'val[32 chars]ft': {'value': 5, 'left': None, 'right': None}[101 chars]one}}  
#### E       - {'left': {'left': None,  
#### E       + {'left': {'left': {'left': None, 'right': None, 'value': 5},  
#### E                   'right': {'left': None, 'right': None, 'value': 3},  
#### E                   'value': 2},  
#### E          'right': {'left': None, 'right': None, 'value': 4},  
#### E          'value': 1}  
####   
#### zipper_test.py:213: AssertionError  
#### _____________________ ZipperTest.test_set_right_with_null ______________________  
####   
#### self = <zipper_test.ZipperTest testMethod=test_set_right_with_null>  
####   
####     def test_set_right_with_null(self):  
####         initial = {  
####             "value": 1,  
####             "left": {  
####                 "value": 2,  
####                 "left": None,  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         expected = {  
####             "value": 1,  
####             "left": {"value": 2, "left": None, "right": None},  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         zipper = Zipper.from_tree(initial)  
####         result = zipper.left().set_right(None).to_tree()  
#### >       self.assertEqual(result, expected)  
#### E       AssertionError: {'val[47 chars]ht': {'value': 3, 'left': None, 'right': None}[49 chars]one}} != {'val[47 chars]ht': None}, 'right': {'value': 4, 'left': None, 'right': None}}  
#### E       + {'left': {'left': None, 'right': None, 'value': 2},  
#### E       - {'left': {'left': None,  
#### E       -           'right': {'left': None, 'right': None, 'value': 3},  
#### E       -           'value': 2},  
#### E          'right': {'left': None, 'right': None, 'value': 4},  
#### E          'value': 1}  
####   
#### zipper_test.py:234: AssertionError  
#### __________________________ ZipperTest.test_set_value ___________________________  
####   
#### self = <zipper_test.ZipperTest testMethod=test_set_value>  
####   
####     def test_set_value(self):  
####         initial = {  
####             "value": 1,  
####             "left": {  
####                 "value": 2,  
####                 "left": None,  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         expected = {  
####             "value": 1,  
####             "left": {  
####                 "value": 5,  
####                 "left": None,  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         zipper = Zipper.from_tree(initial)  
####         result = zipper.left().set_value(5).to_tree()  
#### >       self.assertEqual(result, expected)  
#### E       AssertionError: {'val[21 chars]ue': 2, 'left': None, 'right': {'value': 3, 'l[75 chars]one}} != {'val[21 chars]ue': 5, 'left': None, 'right': {'value': 3, 'l[75 chars]one}}  
#### E         {'left': {'left': None,  
#### E                   'right': {'left': None, 'right': None, 'value': 3},  
#### E       -           'value': 2},  
#### E       ?                    ^  
#### E         
#### E       +           'value': 5},  
#### E       ?                    ^  
#### E         
#### E          'right': {'left': None, 'right': None, 'value': 4},  
#### E          'value': 1}  
####   
#### zipper_test.py:161: AssertionError  
#### ________________ ZipperTest.test_set_value_after_traversing_up _________________  
####   
#### self = <zipper_test.ZipperTest testMethod=test_set_value_after_traversing_up>  
####   
####     def test_set_value_after_traversing_up(self):  
####         initial = {  
####             "value": 1,  
####             "left": {  
####                 "value": 2,  
####                 "left": None,  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         expected = {  
####             "value": 1,  
####             "left": {  
####                 "value": 5,  
####                 "left": None,  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         zipper = Zipper.from_tree(initial)  
####         result = zipper.left().right().up().set_value(5).to_tree()  
#### >       self.assertEqual(result, expected)  
#### E       AssertionError: {'val[21 chars]ue': 2, 'left': None, 'right': {'value': 3, 'l[75 chars]one}} != {'val[21 chars]ue': 5, 'left': None, 'right': {'value': 3, 'l[75 chars]one}}  
#### E         {'left': {'left': None,  
#### E                   'right': {'left': None, 'right': None, 'value': 3},  
#### E       -           'value': 2},  
#### E       ?                    ^  
#### E         
#### E       +           'value': 5},  
#### E       ?                    ^  
#### E         
#### E          'right': {'left': None, 'right': None, 'value': 4},  
#### E          'value': 1}  
####   
#### zipper_test.py:186: AssertionError  
#### ___________________ ZipperTest.test_set_value_on_deep_focus ____________________  
####   
#### self = <zipper_test.ZipperTest testMethod=test_set_value_on_deep_focus>  
####   
####     def test_set_value_on_deep_focus(self):  
####         initial = {  
####             "value": 1,  
####             "left": {  
####                 "value": 2,  
####                 "left": None,  
####                 "right": {"value": 3, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         expected = {  
####             "value": 1,  
####             "left": {  
####                 "value": 2,  
####                 "left": None,  
####                 "right": {"value": 5, "left": None, "right": None},  
####             },  
####             "right": {"value": 4, "left": None, "right": None},  
####         }  
####       
####         zipper = Zipper.from_tree(initial)  
####         result = zipper.left().right().set_value(5).to_tree()  
#### >       self.assertEqual(result, expected)  
#### E       AssertionError: {'val[57 chars]ue': 3, 'left': None, 'right': None}}, 'right'[39 chars]one}} != {'val[57 chars]ue': 5, 'left': None, 'right': None}}, 'right'[39 chars]one}}  
#### E         {'left': {'left': None,  
#### E       -           'right': {'left': None, 'right': None, 'value': 3},  
#### E       ?                                                           ^  
#### E         
#### E       +           'right': {'left': None, 'right': None, 'value': 5},  
#### E       ?                                                           ^  
#### E         
#### E                   'value': 2},  
#### E          'right': {'left': None, 'right': None, 'value': 4},  
#### E          'value': 1}  
####   
#### zipper_test.py:294: AssertionError  
#### =========================== short test summary info ============================  
#### FAILED zipper_test.py::ZipperTest::test_set_left_with_leaf - AssertionError: ...  
#### FAILED zipper_test.py::ZipperTest::test_set_right_with_null - AssertionError:...  
#### FAILED zipper_test.py::ZipperTest::test_set_value - AssertionError: {'val[21 ...  
#### FAILED zipper_test.py::ZipperTest::test_set_value_after_traversing_up - Asser...  
#### FAILED zipper_test.py::ZipperTest::test_set_value_on_deep_focus - AssertionEr...  
#### ========================= 5 failed, 9 passed  ==========================  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in zipper.py to resolve the errors.  

The issue is that the current implementation of `set_value`, `set_left`, and `set_right` only modifies the current `focus` node. However, in a functional zipper, modifying a node should also update the path back to the root, because the parent nodes need to reflect the new child reference to maintain the tree structure correctly when `to_tree` is called.

Currently, `to_tree` reconstructs the tree by walking up the path. If the path nodes (parents) are not updated with the new child references, the reconstructed tree will have the old values/children in the ancestors, even if the focus was modified.

To fix this, the `set_value`, `set_left`, and `set_right` methods need to create a new path where each ancestor node is also updated to point to the new child (the modified focus).

Here is the plan:
1.  Implement a helper method or logic within `set_value`, `set_left`, `set_right` to rebuild the path with updated parent nodes.
2.  When setting a value or child, create a new node for the current focus with the new value/child.
3.  Walk up the existing path, creating new parent nodes that point to the newly created child node.
4.  Return a new `Zipper` with the new root (or updated focus if at root) and the new path.

zipper.py
```python
class Zipper:
    def __init__(self, focus, path=None):
        self.focus = focus
        self.path = path or []

    @staticmethod
    def from_tree(tree):
        return Zipper(tree)

    def value(self):
        return self.focus['value']

    def set_value(self, new_value):
        if self.focus['value'] == new_value:
            return self
        
        new_focus = dict(self.focus)
        new_focus['value'] = new_value
        
        # Rebuild path with updated parents
        new_path = []
        current = new_focus
        for direction, parent in self.path:
            new_parent = dict(parent)
            new_parent[direction] = current
            new_path.append((direction, new_parent))
            current = new_parent
            
        return Zipper(current, new_path)

    def left(self):
        if self.focus['left'] is None:
            return None
        new_path = self.path + [('left', self.focus)]
        return Zipper(self.focus['left'], new_path)

    def set_left(self, new_left):
        if self.focus['left'] == new_left:
            return self

        new_focus = dict(self.focus)
        new_focus['left'] = new_left
        
        # Rebuild path with updated parents
        new_path = []
        current = new_focus
        for direction, parent in self.path:
            new_parent = dict(parent)
            new_parent[direction] = current
            new_path.append((direction, new_parent))
            current = new_parent
            
        return Zipper(current, new_path)

    def right(self):
        if self.focus['right'] is None:
            return None
        new_path = self.path + [('right', self.focus)]
        return Zipper(self.focus['right'], new_path)

    def set_right(self, new_right):
        if self.focus['right'] == new_right:
            return self

        new_focus = dict(self.focus)
        new_focus['right'] = new_right
        
        # Rebuild path with updated parents
        new_path = []
        current = new_focus
        for direction, parent in self.path:
            new_parent = dict(parent)
            new_parent[direction] = current
            new_path.append((direction, new_parent))
            current = new_parent
            
        return Zipper(current, new_path)

    def up(self):
        if not self.path:
            return None
        parent_step, parent_focus = self.path[-1]
        return Zipper(parent_focus, self.path[:-1])

    def to_tree(self):
        if not self.path:
            return self.focus
        zipper = self
        while zipper.path:
            zipper = zipper.up()
        return zipper.focus
```

> Tokens: 4.5k sent, 903 received.  
> Applied edit to zipper.py  
```
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-9.0.2, pluggy-1.6.0
rootdir: zipper
plugins: cov-7.0.0, env-1.6.0, anyio-4.12.1
collected 14 items

zipper_test.py ..........F...                                            [100%]

=================================== FAILURES ===================================
___________________ ZipperTest.test_set_value_on_deep_focus ____________________

self = <zipper_test.ZipperTest testMethod=test_set_value_on_deep_focus>

    def test_set_value_on_deep_focus(self):
        initial = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 3, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        expected = {
            "value": 1,
            "left": {
                "value": 2,
                "left": None,
                "right": {"value": 5, "left": None, "right": None},
            },
            "right": {"value": 4, "left": None, "right": None},
        }
    
        zipper = Zipper.from_tree(initial)
        result = zipper.left().right().set_value(5).to_tree()
>       self.assertEqual(result, expected)
E       AssertionError: {'val[21 chars]ue': 5, 'left': None, 'right': None}, 'right':[38 chars]one}} != {'val[21 chars]ue': 2, 'left': None, 'right': {'value': 5, 'l[75 chars]one}}
E       + {'left': {'left': None,
E       - {'left': {'left': None, 'right': None, 'value': 5},
E       ?          ---------
E       
E       +           'right': {'left': None, 'right': None, 'value': 5},
E       ? +++++++++++++++++++
E       
E       +           'value': 2},
E          'right': {'left': None, 'right': None, 'value': 4},
E          'value': 1}

zipper_test.py:294: AssertionError
=========================== short test summary info ============================
FAILED zipper_test.py::ZipperTest::test_set_value_on_deep_focus - AssertionEr...
========================= 1 failed, 13 passed  =========================

```