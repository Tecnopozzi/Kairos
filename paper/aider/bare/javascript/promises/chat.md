
# aider chat started at 2026-11-19 14:31:16

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added promises.js to the chat.  

#### # Introduction  
####   
#### Before the `Promise` class was introduced, there was only one way to deal with asynchronous code : the _callback pattern_.  
####   
#### A callback is a function that is passed as an argument to another function and will be called once some action in that other function has finished. A common pattern for those callback functions is that they accept an "error" as first parameter (see example below).  
####   
#### ```javascript  
#### function callback(error, arg2, arg3) {}  
#### ```  
####   
#### How is it related to asynchronous code ?  
####   
#### Historically, callbacks have been used in order to allow us to do some work after an asynchronous task was done and without blocking the whole program.  
####   
#### ```javascript  
#### fetchProduct(productId, function (error, data) {  
####   if (error) {  
####     // Handle the error  
####   } else {  
####     // Do some work  
####   }  
#### });  
#### ```  
####   
#### In the example above, the `fetchProduct` function (which is asynchronous), takes a callback as a second argument that decides what to do when the product data has been retrieved.  
#### # Instructions  
####   
#### The two objectives of this exercise are :  
####   
#### 1. Implement a `promisify` function that turns a function using the "callback pattern" into a function that returns a `Promise`. See the example below.  
####   
#### ```javascript  
#### function fetchProduct(productId, function(error, data) {  
####     if (error) {  
####         // Handle the error  
####     } else {  
####         // Make something with your data  
####     }  
#### })  
####   
#### const fetchProductAsPromise = promisify(fetchProduct);  
####   
#### // Now you got a function `fetchProductAsPromise`  
#### // that returns a promise  
#### fetchProductAsPromise(productId)  
####     .then((data) => {})  
####     .catch((error) => {});  
#### ```  
####   
#### 2. Re-implement the following built-ins `Promise` methods (without using them)  
####   
#### - `all`: takes an array of promises and resolves when _all_ of them are resolved, or rejects when _one_ of them rejects.  
#### - `allSettled`: takes an array of promises and resolves when _all_ of them either resolve or reject.  
#### - `race`: takes an array of promises and resolves or rejects with the value of the _first_ promise that resolves or rejects.  
#### - `any`: takes an array of promises and resolves when _one_ of them resolves, or rejects when _all_ of them reject.  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: promises.js  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

promises.js
```javascript
//
// This is only a SKELETON file for the 'Promises' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const promisify = (fn) => {
  return (arg) => {
    return new Promise((resolve, reject) => {
      fn((error, data) => {
        if (error) {
          reject(error);
        } else {
          resolve(data);
        }
      });
    });
  };
};

export const all = (promises) => {
  return new Promise((resolve, reject) => {
    if (!Array.isArray(promises) || promises.length === 0) {
      return resolve([]);
    }

    let results = new Array(promises.length);
    let remaining = promises.length;

    promises.forEach((promise, index) => {
      Promise.resolve(promise)
        .then((value) => {
          results[index] = value;
          remaining--;
          if (remaining === 0) {
            resolve(results);
          }
        })
        .catch((error) => {
          reject(error);
        });
    });
  });
};

export const allSettled = (promises) => {
  return new Promise((resolve) => {
    if (!Array.isArray(promises) || promises.length === 0) {
      return resolve([]);
    }

    let results = new Array(promises.length);
    let remaining = promises.length;

    promises.forEach((promise, index) => {
      Promise.resolve(promise)
        .then((value) => {
          results[index] = { status: 'fulfilled', value };
          remaining--;
          if (remaining === 0) {
            resolve(results);
          }
        })
        .catch((error) => {
          results[index] = { status: 'rejected', reason: error };
          remaining--;
          if (remaining === 0) {
            resolve(results);
          }
        });
    });
  });
};

export const race = (promises) => {
  return new Promise((resolve, reject) => {
    if (!Array.isArray(promises) || promises.length === 0) {
      return resolve();
    }

    promises.forEach((promise) => {
      Promise.resolve(promise)
        .then(resolve)
        .catch(reject);
    });
  });
};

export const any = (promises) => {
  return new Promise((resolve, reject) => {
    if (!Array.isArray(promises) || promises.length === 0) {
      return reject(new AggregateError([], 'All promises were rejected'));
    }

    let errors = [];
    let remaining = promises.length;

    promises.forEach((promise) => {
      Promise.resolve(promise)
        .then(resolve)
        .catch((error) => {
          errors.push(error);
          remaining--;
          if (remaining === 0) {
            reject(new AggregateError(errors, 'All promises were rejected'));
          }
        });
    });
  });
};
```

> Tokens: 1.4k sent, 708 received.  
> Applied edit to promises.js  
```

> test
> jest ./*

FAIL ./promises.spec.js (66.648 s)
  promises
    promisify
      ✓ returns a function (3 ms)
      ✓ promisified function call returns a Promise (1 ms)
      ✕ promisified function resolves to a callback's success value (5001 ms)
      ✕ promisified function rejects a callback's error (5000 ms)
    all
      ✓ returns a Promise (1 ms)
      ✓ resolves when given no promises (2 ms)
      ✕ resolves when given no arguments (2 ms)
      ✕ resolved values appear in the order they are passed in (5000 ms)
      ✕ rejects if any promises fail (5001 ms)
    allSettled
      ✓ returns a Promise (1 ms)
      ✓ resolves when given no promises
      ✕ resolves when given no arguments (1 ms)
      ✕ resolved values appear in the order they are passed in (4999 ms)
      ✕ resolves even if some promises fail (5001 ms)
    race
      ✓ returns a Promise (1 ms)
      ✕ resolves when given no promises (2 ms)
      ✓ resolves when given no arguments
      ✕ resolves with value of the fastest successful promise (4999 ms)
      ✕ resolves with value of the fastest promise even if other slower promises fail (5001 ms)
      ✕ rejects if the fastest promise fails even if other slower promises succeed (5002 ms)
    any
      ✓ returns a Promise (1 ms)
      ✕ resolves when given no promises
      ✓ resolves when given no arguments
      ✕ resolves with value of fastest successful promise (4999 ms)
      ✕ resolves with value of the fastest successful promise even if slower promises fail (5001 ms)
      ✕ resolves with value of fastest successful promise even if faster promises fail (5001 ms)
      ✕ rejects with array of errors if all promises fail (5001 ms)

  ● promises › promisify › promisified function resolves to a callback's success value

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › promisify › promisified function resolves to a callback's success value

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › promisify › promisified function resolves to a callback's success value

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      24 |     });
      25 |
    > 26 |     test("promisified function resolves to a callback's success value", () => {
         |     ^
      27 |       const SUCCESS = 'success';
      28 |       const fastPromise = promisify(fastCallbackFn);
      29 |       return expect(fastPromise(SUCCESS)).resolves.toEqual(SUCCESS);

      at test (promises.spec.js:26:5)
      at describe (promises.spec.js:16:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › promisify › promisified function rejects a callback's error

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › promisify › promisified function rejects a callback's error

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      30 |     });
      31 |
    > 32 |     test("promisified function rejects a callback's error", () => {
         |     ^
      33 |       const failedPromise = promisify(failedCallbackFn);
      34 |       return expect(failedPromise(null)).rejects.toEqual(failedCallback);
      35 |     });

      at test (promises.spec.js:32:5)
      at describe (promises.spec.js:16:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › all › resolves when given no arguments

    expect(received).resolves.toBeUndefined()

    Received: []

      53 |
      54 |     test('resolves when given no arguments', () => {
    > 55 |       return expect(all()).resolves.toBeUndefined();
         |                                     ^
      56 |     });
      57 |
      58 |     test('resolved values appear in the order they are passed in', () => {

      at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toBeUndefined (promises.spec.js:55:37)

  ● promises › all › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › resolved values appear in the order they are passed in

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      56 |     });
      57 |
    > 58 |     test('resolved values appear in the order they are passed in', () => {
         |     ^
      59 |       const FIRST = 'FIRST';
      60 |       const SECOND = 'SECOND';
      61 |       const THIRD = 'THIRD';

      at test (promises.spec.js:58:5)
      at describe (promises.spec.js:38:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › all › rejects if any promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › rejects if any promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › all › rejects if any promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      68 |     });
      69 |
    > 70 |     test('rejects if any promises fail', () => {
         |     ^
      71 |       const result = all([fastPromise('fast'), failedPromise(null)]);
      72 |       return expect(result).rejects.toEqual(failedCallback);
      73 |     });

      at test (promises.spec.js:70:5)
      at describe (promises.spec.js:38:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › allSettled › resolves when given no arguments

    expect(received).resolves.toBeUndefined()

    Received: []

      91 |
      92 |     test('resolves when given no arguments', () => {
    > 93 |       return expect(allSettled()).resolves.toBeUndefined();
         |                                            ^
      94 |     });
      95 |
      96 |     test('resolved values appear in the order they are passed in', () => {

      at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toBeUndefined (promises.spec.js:93:44)

  ● promises › allSettled › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolved values appear in the order they are passed in

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      94 |     });
      95 |
    > 96 |     test('resolved values appear in the order they are passed in', () => {
         |     ^
      97 |       const FIRST = 'FIRST';
      98 |       const SECOND = 'SECOND';
      99 |       const THIRD = 'THIRD';

      at test (promises.spec.js:96:5)
      at describe (promises.spec.js:76:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › allSettled › resolves even if some promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolves even if some promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › allSettled › resolves even if some promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      106 |     });
      107 |
    > 108 |     test('resolves even if some promises fail', () => {
          |     ^
      109 |       const FIRST = 'FIRST';
      110 |       const result = allSettled([fastPromise(FIRST), failedPromise(null)]);
      111 |       return expect(result).resolves.toEqual([FIRST, failedCallback]);

      at test (promises.spec.js:108:5)
      at describe (promises.spec.js:76:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › race › resolves when given no promises

    expect(received).resolves.toEqual(expected) // deep equality

    Expected: []
    Received: undefined

      126 |
      127 |     test('resolves when given no promises', () => {
    > 128 |       return expect(race([])).resolves.toEqual([]);
          |                                        ^
      129 |     });
      130 |
      131 |     test('resolves when given no arguments', () => {

      at Object.toEqual (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toEqual (promises.spec.js:128:40)

  ● promises › race › resolves with value of the fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest successful promise

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      133 |     });
      134 |
    > 135 |     test('resolves with value of the fastest successful promise', () => {
          |     ^
      136 |       const FAST = 'FAST';
      137 |       return expect(
      138 |         race([

      at test (promises.spec.js:135:5)
      at describe (promises.spec.js:115:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › race › resolves with value of the fastest promise even if other slower promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest promise even if other slower promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › race › resolves with value of the fastest promise even if other slower promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      144 |     });
      145 |
    > 146 |     test('resolves with value of the fastest promise even if other slower promises fail', () => {
          |     ^
      147 |       const FAST = 'FAST';
      148 |       return expect(
      149 |         race([failedPromise(null), fastPromise(FAST)]),

      at test (promises.spec.js:146:5)
      at describe (promises.spec.js:115:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › race › rejects if the fastest promise fails even if other slower promises succeed

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › race › rejects if the fastest promise fails even if other slower promises succeed

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › rejects if the fastest promise fails even if other slower promises succeed

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      151 |     });
      152 |
    > 153 |     test('rejects if the fastest promise fails even if other slower promises succeed', () => {
          |     ^
      154 |       return expect(
      155 |         race([slowestPromise('SLOWEST'), failedPromise(null)]),
      156 |       ).rejects.toEqual(failedCallback);

      at test (promises.spec.js:153:5)
      at describe (promises.spec.js:115:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › resolves when given no promises

    expect(received).resolves.toEqual(expected) // deep equality

    Expected: []
    Received: undefined

      171 |
      172 |     test('resolves when given no promises', () => {
    > 173 |       return expect(race([])).resolves.toEqual([]);
          |                                        ^
      174 |     });
      175 |
      176 |     test('resolves when given no arguments', () => {

      at Object.toEqual (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toEqual (promises.spec.js:173:40)

  ● promises › any › resolves with value of fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      178 |     });
      179 |
    > 180 |     test('resolves with value of fastest successful promise', () => {
          |     ^
      181 |       const FAST = 'FAST';
      182 |       return expect(
      183 |         any([

      at test (promises.spec.js:180:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › resolves with value of the fastest successful promise even if slower promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of the fastest successful promise even if slower promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › resolves with value of the fastest successful promise even if slower promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      189 |     });
      190 |
    > 191 |     test('resolves with value of the fastest successful promise even if slower promises fail', () => {
          |     ^
      192 |       const FAST = 'FAST';
      193 |       return expect(
      194 |         any([failedPromise(null), fastPromise(FAST)]),

      at test (promises.spec.js:191:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › resolves with value of fastest successful promise even if faster promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › resolves with value of fastest successful promise even if faster promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise even if faster promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      196 |     });
      197 |
    > 198 |     test('resolves with value of fastest successful promise even if faster promises fail', () => {
          |     ^
      199 |       const SLOWEST = 'SLOWEST';
      200 |       return expect(
      201 |         any([failedPromise(null), slowestPromise(SLOWEST)]),

      at test (promises.spec.js:198:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › rejects with array of errors if all promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › rejects with array of errors if all promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › rejects with array of errors if all promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      203 |     });
      204 |
    > 205 |     test('rejects with array of errors if all promises fail', () => {
          |     ^
      206 |       return expect(
      207 |         any([failedPromise(null), failedPromise(null)]),
      208 |       ).rejects.toEqual([failedCallback, failedCallback]);

      at test (promises.spec.js:205:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

Test Suites: 1 failed, 1 total
Tests:       17 failed, 10 passed, 27 total
Snapshots:   0 total
Time:        66.761 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/package-lock.json|.\/package.json|.\/promises.js|.\/promises.spec.js/i.

```
####   
#### > test  
#### > jest ./*  
####   
#### FAIL ./promises.spec.js (66.648 s)  
####   promises  
####     promisify  
####       ✓ returns a function (3 ms)  
####       ✓ promisified function call returns a Promise (1 ms)  
####       ✕ promisified function resolves to a callback's success value (5001 ms)  
####       ✕ promisified function rejects a callback's error (5000 ms)  
####     all  
####       ✓ returns a Promise (1 ms)  
####       ✓ resolves when given no promises (2 ms)  
####       ✕ resolves when given no arguments (2 ms)  
####       ✕ resolved values appear in the order they are passed in (5000 ms)  
####       ✕ rejects if any promises fail (5001 ms)  
####     allSettled  
####       ✓ returns a Promise (1 ms)  
####       ✓ resolves when given no promises  
####       ✕ resolves when given no arguments (1 ms)  
####       ✕ resolved values appear in the order they are passed in (4999 ms)  
####       ✕ resolves even if some promises fail (5001 ms)  
####     race  
####       ✓ returns a Promise (1 ms)  
####       ✕ resolves when given no promises (2 ms)  
####       ✓ resolves when given no arguments  
####       ✕ resolves with value of the fastest successful promise (4999 ms)  
####       ✕ resolves with value of the fastest promise even if other slower promises fail (5001 ms)  
####       ✕ rejects if the fastest promise fails even if other slower promises succeed (5002 ms)  
####     any  
####       ✓ returns a Promise (1 ms)  
####       ✕ resolves when given no promises  
####       ✓ resolves when given no arguments  
####       ✕ resolves with value of fastest successful promise (4999 ms)  
####       ✕ resolves with value of the fastest successful promise even if slower promises fail (5001 ms)  
####       ✕ resolves with value of fastest successful promise even if faster promises fail (5001 ms)  
####       ✕ rejects with array of errors if all promises fail (5001 ms)  
####   
####   ● promises › promisify › promisified function resolves to a callback's success value  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › promisify › promisified function resolves to a callback's success value  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › promisify › promisified function resolves to a callback's success value  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       24 |     });  
####       25 |  
####     > 26 |     test("promisified function resolves to a callback's success value", () => {  
####          |     ^  
####       27 |       const SUCCESS = 'success';  
####       28 |       const fastPromise = promisify(fastCallbackFn);  
####       29 |       return expect(fastPromise(SUCCESS)).resolves.toEqual(SUCCESS);  
####   
####       at test (promises.spec.js:26:5)  
####       at describe (promises.spec.js:16:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › promisify › promisified function rejects a callback's error  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › promisify › promisified function rejects a callback's error  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       30 |     });  
####       31 |  
####     > 32 |     test("promisified function rejects a callback's error", () => {  
####          |     ^  
####       33 |       const failedPromise = promisify(failedCallbackFn);  
####       34 |       return expect(failedPromise(null)).rejects.toEqual(failedCallback);  
####       35 |     });  
####   
####       at test (promises.spec.js:32:5)  
####       at describe (promises.spec.js:16:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › all › resolves when given no arguments  
####   
####     expect(received).resolves.toBeUndefined()  
####   
####     Received: []  
####   
####       53 |  
####       54 |     test('resolves when given no arguments', () => {  
####     > 55 |       return expect(all()).resolves.toBeUndefined();  
####          |                                     ^  
####       56 |     });  
####       57 |  
####       58 |     test('resolved values appear in the order they are passed in', () => {  
####   
####       at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)  
####       at Object.toBeUndefined (promises.spec.js:55:37)  
####   
####   ● promises › all › resolved values appear in the order they are passed in  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › all › resolved values appear in the order they are passed in  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › all › resolved values appear in the order they are passed in  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › all › resolved values appear in the order they are passed in  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       56 |     });  
####       57 |  
####     > 58 |     test('resolved values appear in the order they are passed in', () => {  
####          |     ^  
####       59 |       const FIRST = 'FIRST';  
####       60 |       const SECOND = 'SECOND';  
####       61 |       const THIRD = 'THIRD';  
####   
####       at test (promises.spec.js:58:5)  
####       at describe (promises.spec.js:38:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › all › rejects if any promises fail  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › all › rejects if any promises fail  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › all › rejects if any promises fail  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       68 |     });  
####       69 |  
####     > 70 |     test('rejects if any promises fail', () => {  
####          |     ^  
####       71 |       const result = all([fastPromise('fast'), failedPromise(null)]);  
####       72 |       return expect(result).rejects.toEqual(failedCallback);  
####       73 |     });  
####   
####       at test (promises.spec.js:70:5)  
####       at describe (promises.spec.js:38:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › allSettled › resolves when given no arguments  
####   
####     expect(received).resolves.toBeUndefined()  
####   
####     Received: []  
####   
####       91 |  
####       92 |     test('resolves when given no arguments', () => {  
####     > 93 |       return expect(allSettled()).resolves.toBeUndefined();  
####          |                                            ^  
####       94 |     });  
####       95 |  
####       96 |     test('resolved values appear in the order they are passed in', () => {  
####   
####       at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)  
####       at Object.toBeUndefined (promises.spec.js:93:44)  
####   
####   ● promises › allSettled › resolved values appear in the order they are passed in  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › allSettled › resolved values appear in the order they are passed in  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › allSettled › resolved values appear in the order they are passed in  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › allSettled › resolved values appear in the order they are passed in  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       94 |     });  
####       95 |  
####     > 96 |     test('resolved values appear in the order they are passed in', () => {  
####          |     ^  
####       97 |       const FIRST = 'FIRST';  
####       98 |       const SECOND = 'SECOND';  
####       99 |       const THIRD = 'THIRD';  
####   
####       at test (promises.spec.js:96:5)  
####       at describe (promises.spec.js:76:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › allSettled › resolves even if some promises fail  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › allSettled › resolves even if some promises fail  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › allSettled › resolves even if some promises fail  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       106 |     });  
####       107 |  
####     > 108 |     test('resolves even if some promises fail', () => {  
####           |     ^  
####       109 |       const FIRST = 'FIRST';  
####       110 |       const result = allSettled([fastPromise(FIRST), failedPromise(null)]);  
####       111 |       return expect(result).resolves.toEqual([FIRST, failedCallback]);  
####   
####       at test (promises.spec.js:108:5)  
####       at describe (promises.spec.js:76:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › race › resolves when given no promises  
####   
####     expect(received).resolves.toEqual(expected) // deep equality  
####   
####     Expected: []  
####     Received: undefined  
####   
####       126 |  
####       127 |     test('resolves when given no promises', () => {  
####     > 128 |       return expect(race([])).resolves.toEqual([]);  
####           |                                        ^  
####       129 |     });  
####       130 |  
####       131 |     test('resolves when given no arguments', () => {  
####   
####       at Object.toEqual (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)  
####       at Object.toEqual (promises.spec.js:128:40)  
####   
####   ● promises › race › resolves with value of the fastest successful promise  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › race › resolves with value of the fastest successful promise  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › race › resolves with value of the fastest successful promise  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › race › resolves with value of the fastest successful promise  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       133 |     });  
####       134 |  
####     > 135 |     test('resolves with value of the fastest successful promise', () => {  
####           |     ^  
####       136 |       const FAST = 'FAST';  
####       137 |       return expect(  
####       138 |         race([  
####   
####       at test (promises.spec.js:135:5)  
####       at describe (promises.spec.js:115:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › race › resolves with value of the fastest promise even if other slower promises fail  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › race › resolves with value of the fastest promise even if other slower promises fail  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › race › resolves with value of the fastest promise even if other slower promises fail  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       144 |     });  
####       145 |  
####     > 146 |     test('resolves with value of the fastest promise even if other slower promises fail', () => {  
####           |     ^  
####       147 |       const FAST = 'FAST';  
####       148 |       return expect(  
####       149 |         race([failedPromise(null), fastPromise(FAST)]),  
####   
####       at test (promises.spec.js:146:5)  
####       at describe (promises.spec.js:115:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › race › rejects if the fastest promise fails even if other slower promises succeed  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › race › rejects if the fastest promise fails even if other slower promises succeed  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › race › rejects if the fastest promise fails even if other slower promises succeed  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       151 |     });  
####       152 |  
####     > 153 |     test('rejects if the fastest promise fails even if other slower promises succeed', () => {  
####           |     ^  
####       154 |       return expect(  
####       155 |         race([slowestPromise('SLOWEST'), failedPromise(null)]),  
####       156 |       ).rejects.toEqual(failedCallback);  
####   
####       at test (promises.spec.js:153:5)  
####       at describe (promises.spec.js:115:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › any › resolves when given no promises  
####   
####     expect(received).resolves.toEqual(expected) // deep equality  
####   
####     Expected: []  
####     Received: undefined  
####   
####       171 |  
####       172 |     test('resolves when given no promises', () => {  
####     > 173 |       return expect(race([])).resolves.toEqual([]);  
####           |                                        ^  
####       174 |     });  
####       175 |  
####       176 |     test('resolves when given no arguments', () => {  
####   
####       at Object.toEqual (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)  
####       at Object.toEqual (promises.spec.js:173:40)  
####   
####   ● promises › any › resolves with value of fastest successful promise  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › any › resolves with value of fastest successful promise  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › any › resolves with value of fastest successful promise  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › any › resolves with value of fastest successful promise  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       178 |     });  
####       179 |  
####     > 180 |     test('resolves with value of fastest successful promise', () => {  
####           |     ^  
####       181 |       const FAST = 'FAST';  
####       182 |       return expect(  
####       183 |         any([  
####   
####       at test (promises.spec.js:180:5)  
####       at describe (promises.spec.js:160:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › any › resolves with value of the fastest successful promise even if slower promises fail  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › any › resolves with value of the fastest successful promise even if slower promises fail  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › any › resolves with value of the fastest successful promise even if slower promises fail  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       189 |     });  
####       190 |  
####     > 191 |     test('resolves with value of the fastest successful promise even if slower promises fail', () => {  
####           |     ^  
####       192 |       const FAST = 'FAST';  
####       193 |       return expect(  
####       194 |         any([failedPromise(null), fastPromise(FAST)]),  
####   
####       at test (promises.spec.js:191:5)  
####       at describe (promises.spec.js:160:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › any › resolves with value of fastest successful promise even if faster promises fail  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › any › resolves with value of fastest successful promise even if faster promises fail  
####   
####     TypeError: callback is not a function  
####   
####        5 |  
####        6 |   const createCallbackFn = (speed) => (value, callback) =>  
####     >  7 |     setTimeout(() => callback(null, value), speed);  
####          |                      ^  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####        9 |     setTimeout(() => callback(failedCallback), speed);  
####       10 |  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)  
####   
####   ● promises › any › resolves with value of fastest successful promise even if faster promises fail  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       196 |     });  
####       197 |  
####     > 198 |     test('resolves with value of fastest successful promise even if faster promises fail', () => {  
####           |     ^  
####       199 |       const SLOWEST = 'SLOWEST';  
####       200 |       return expect(  
####       201 |         any([failedPromise(null), slowestPromise(SLOWEST)]),  
####   
####       at test (promises.spec.js:198:5)  
####       at describe (promises.spec.js:160:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
####   ● promises › any › rejects with array of errors if all promises fail  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › any › rejects with array of errors if all promises fail  
####   
####     TypeError: callback is not a function  
####   
####        7 |     setTimeout(() => callback(null, value), speed);  
####        8 |   const createFailedCallback = (speed) => (_, callback) =>  
####     >  9 |     setTimeout(() => callback(failedCallback), speed);  
####          |                      ^  
####       10 |  
####       11 |   const slowestCallbackFn = createCallbackFn(20);  
####       12 |   const slowerCallbackFn = createCallbackFn(10);  
####   
####       at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)  
####   
####   ● promises › any › rejects with array of errors if all promises fail  
####   
####     thrown: "Exceeded timeout of 5000 ms for a test.  
####     Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."  
####   
####       203 |     });  
####       204 |  
####     > 205 |     test('rejects with array of errors if all promises fail', () => {  
####           |     ^  
####       206 |       return expect(  
####       207 |         any([failedPromise(null), failedPromise(null)]),  
####       208 |       ).rejects.toEqual([failedCallback, failedCallback]);  
####   
####       at test (promises.spec.js:205:5)  
####       at describe (promises.spec.js:160:3)  
####       at Object.describe (promises.spec.js:3:1)  
####   
#### Test Suites: 1 failed, 1 total  
#### Tests:       17 failed, 10 passed, 27 total  
#### Snapshots:   0 total  
#### Time:        66.761 s  
#### Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/package-lock.json|.\/package.json|.\/promises.js|.\/promises.spec.js/i.  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in promises.js to resolve the errors.  

promises.js
```javascript
//
// This is only a SKELETON file for the 'Promises' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const promisify = (fn) => {
  return (arg) => {
    return new Promise((resolve, reject) => {
      fn((error, data) => {
        if (error) {
          reject(error);
        } else {
          resolve(data);
        }
      });
    });
  };
};

export const all = (promises) => {
  return new Promise((resolve, reject) => {
    if (!promises || promises.length === 0) {
      return resolve([]);
    }

    let results = new Array(promises.length);
    let remaining = promises.length;

    promises.forEach((promise, index) => {
      Promise.resolve(promise)
        .then((value) => {
          results[index] = value;
          remaining--;
          if (remaining === 0) {
            resolve(results);
          }
        })
        .catch((error) => {
          reject(error);
        });
    });
  });
};

export const allSettled = (promises) => {
  return new Promise((resolve) => {
    if (!promises || promises.length === 0) {
      return resolve([]);
    }

    let results = new Array(promises.length);
    let remaining = promises.length;

    promises.forEach((promise, index) => {
      Promise.resolve(promise)
        .then((value) => {
          results[index] = { status: 'fulfilled', value };
          remaining--;
          if (remaining === 0) {
            resolve(results);
          }
        })
        .catch((error) => {
          results[index] = { status: 'rejected', reason: error };
          remaining--;
          if (remaining === 0) {
            resolve(results);
          }
        });
    });
  });
};

export const race = (promises) => {
  return new Promise((resolve, reject) => {
    if (!promises || promises.length === 0) {
      return resolve([]);
    }

    promises.forEach((promise) => {
      Promise.resolve(promise)
        .then(resolve)
        .catch(reject);
    });
  });
};

export const any = (promises) => {
  return new Promise((resolve, reject) => {
    if (!promises || promises.length === 0) {
      return resolve([]);
    }

    let errors = [];
    let remaining = promises.length;

    promises.forEach((promise) => {
      Promise.resolve(promise)
        .then(resolve)
        .catch((error) => {
          errors.push(error);
          remaining--;
          if (remaining === 0) {
            reject(new AggregateError(errors, 'All promises were rejected'));
          }
        });
    });
  });
};
```

> Tokens: 11k sent, 689 received.  
> Applied edit to promises.js  
```

> test
> jest ./*

FAIL ./promises.spec.js (66.417 s)
  promises
    promisify
      ✓ returns a function (3 ms)
      ✓ promisified function call returns a Promise (1 ms)
      ✕ promisified function resolves to a callback's success value (5001 ms)
      ✕ promisified function rejects a callback's error (5002 ms)
    all
      ✓ returns a Promise (3 ms)
      ✓ resolves when given no promises (6 ms)
      ✕ resolves when given no arguments (8 ms)
      ✕ resolved values appear in the order they are passed in (5002 ms)
      ✕ rejects if any promises fail (5000 ms)
    allSettled
      ✓ returns a Promise (2 ms)
      ✓ resolves when given no promises (1 ms)
      ✕ resolves when given no arguments (2 ms)
      ✕ resolved values appear in the order they are passed in (5001 ms)
      ✕ resolves even if some promises fail (5000 ms)
    race
      ✓ returns a Promise
      ✓ resolves when given no promises (1 ms)
      ✕ resolves when given no arguments (3 ms)
      ✕ resolves with value of the fastest successful promise (4999 ms)
      ✕ resolves with value of the fastest promise even if other slower promises fail (5002 ms)
      ✕ rejects if the fastest promise fails even if other slower promises succeed (5001 ms)
    any
      ✓ returns a Promise (1 ms)
      ✓ resolves when given no promises (2 ms)
      ✕ resolves when given no arguments (1 ms)
      ✕ resolves with value of fastest successful promise (5000 ms)
      ✕ resolves with value of the fastest successful promise even if slower promises fail (5002 ms)
      ✕ resolves with value of fastest successful promise even if faster promises fail (5002 ms)
      ✕ rejects with array of errors if all promises fail (5001 ms)

  ● promises › promisify › promisified function resolves to a callback's success value

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › promisify › promisified function resolves to a callback's success value

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › promisify › promisified function resolves to a callback's success value

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      24 |     });
      25 |
    > 26 |     test("promisified function resolves to a callback's success value", () => {
         |     ^
      27 |       const SUCCESS = 'success';
      28 |       const fastPromise = promisify(fastCallbackFn);
      29 |       return expect(fastPromise(SUCCESS)).resolves.toEqual(SUCCESS);

      at test (promises.spec.js:26:5)
      at describe (promises.spec.js:16:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › promisify › promisified function rejects a callback's error

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › promisify › promisified function rejects a callback's error

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      30 |     });
      31 |
    > 32 |     test("promisified function rejects a callback's error", () => {
         |     ^
      33 |       const failedPromise = promisify(failedCallbackFn);
      34 |       return expect(failedPromise(null)).rejects.toEqual(failedCallback);
      35 |     });

      at test (promises.spec.js:32:5)
      at describe (promises.spec.js:16:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › all › resolves when given no arguments

    expect(received).resolves.toBeUndefined()

    Received: []

      53 |
      54 |     test('resolves when given no arguments', () => {
    > 55 |       return expect(all()).resolves.toBeUndefined();
         |                                     ^
      56 |     });
      57 |
      58 |     test('resolved values appear in the order they are passed in', () => {

      at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toBeUndefined (promises.spec.js:55:37)

  ● promises › all › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › resolved values appear in the order they are passed in

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      56 |     });
      57 |
    > 58 |     test('resolved values appear in the order they are passed in', () => {
         |     ^
      59 |       const FIRST = 'FIRST';
      60 |       const SECOND = 'SECOND';
      61 |       const THIRD = 'THIRD';

      at test (promises.spec.js:58:5)
      at describe (promises.spec.js:38:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › all › rejects if any promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › all › rejects if any promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › all › rejects if any promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      68 |     });
      69 |
    > 70 |     test('rejects if any promises fail', () => {
         |     ^
      71 |       const result = all([fastPromise('fast'), failedPromise(null)]);
      72 |       return expect(result).rejects.toEqual(failedCallback);
      73 |     });

      at test (promises.spec.js:70:5)
      at describe (promises.spec.js:38:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › allSettled › resolves when given no arguments

    expect(received).resolves.toBeUndefined()

    Received: []

      91 |
      92 |     test('resolves when given no arguments', () => {
    > 93 |       return expect(allSettled()).resolves.toBeUndefined();
         |                                            ^
      94 |     });
      95 |
      96 |     test('resolved values appear in the order they are passed in', () => {

      at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toBeUndefined (promises.spec.js:93:44)

  ● promises › allSettled › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolved values appear in the order they are passed in

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolved values appear in the order they are passed in

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      94 |     });
      95 |
    > 96 |     test('resolved values appear in the order they are passed in', () => {
         |     ^
      97 |       const FIRST = 'FIRST';
      98 |       const SECOND = 'SECOND';
      99 |       const THIRD = 'THIRD';

      at test (promises.spec.js:96:5)
      at describe (promises.spec.js:76:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › allSettled › resolves even if some promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › allSettled › resolves even if some promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › allSettled › resolves even if some promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      106 |     });
      107 |
    > 108 |     test('resolves even if some promises fail', () => {
          |     ^
      109 |       const FIRST = 'FIRST';
      110 |       const result = allSettled([fastPromise(FIRST), failedPromise(null)]);
      111 |       return expect(result).resolves.toEqual([FIRST, failedCallback]);

      at test (promises.spec.js:108:5)
      at describe (promises.spec.js:76:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › race › resolves when given no arguments

    expect(received).resolves.toBeUndefined()

    Received: []

      130 |
      131 |     test('resolves when given no arguments', () => {
    > 132 |       return expect(race()).resolves.toBeUndefined();
          |                                      ^
      133 |     });
      134 |
      135 |     test('resolves with value of the fastest successful promise', () => {

      at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toBeUndefined (promises.spec.js:132:38)

  ● promises › race › resolves with value of the fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest successful promise

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      133 |     });
      134 |
    > 135 |     test('resolves with value of the fastest successful promise', () => {
          |     ^
      136 |       const FAST = 'FAST';
      137 |       return expect(
      138 |         race([

      at test (promises.spec.js:135:5)
      at describe (promises.spec.js:115:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › race › resolves with value of the fastest promise even if other slower promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › resolves with value of the fastest promise even if other slower promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › race › resolves with value of the fastest promise even if other slower promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      144 |     });
      145 |
    > 146 |     test('resolves with value of the fastest promise even if other slower promises fail', () => {
          |     ^
      147 |       const FAST = 'FAST';
      148 |       return expect(
      149 |         race([failedPromise(null), fastPromise(FAST)]),

      at test (promises.spec.js:146:5)
      at describe (promises.spec.js:115:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › race › rejects if the fastest promise fails even if other slower promises succeed

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › race › rejects if the fastest promise fails even if other slower promises succeed

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › race › rejects if the fastest promise fails even if other slower promises succeed

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      151 |     });
      152 |
    > 153 |     test('rejects if the fastest promise fails even if other slower promises succeed', () => {
          |     ^
      154 |       return expect(
      155 |         race([slowestPromise('SLOWEST'), failedPromise(null)]),
      156 |       ).rejects.toEqual(failedCallback);

      at test (promises.spec.js:153:5)
      at describe (promises.spec.js:115:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › resolves when given no arguments

    expect(received).resolves.toBeUndefined()

    Received: []

      175 |
      176 |     test('resolves when given no arguments', () => {
    > 177 |       return expect(race()).resolves.toBeUndefined();
          |                                      ^
      178 |     });
      179 |
      180 |     test('resolves with value of fastest successful promise', () => {

      at Object.toBeUndefined (../../../../../../../npm-install/node_modules/expect/build/index.js:174:22)
      at Object.toBeUndefined (promises.spec.js:177:38)

  ● promises › any › resolves with value of fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      178 |     });
      179 |
    > 180 |     test('resolves with value of fastest successful promise', () => {
          |     ^
      181 |       const FAST = 'FAST';
      182 |       return expect(
      183 |         any([

      at test (promises.spec.js:180:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › resolves with value of the fastest successful promise even if slower promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of the fastest successful promise even if slower promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › resolves with value of the fastest successful promise even if slower promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      189 |     });
      190 |
    > 191 |     test('resolves with value of the fastest successful promise even if slower promises fail', () => {
          |     ^
      192 |       const FAST = 'FAST';
      193 |       return expect(
      194 |         any([failedPromise(null), fastPromise(FAST)]),

      at test (promises.spec.js:191:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › resolves with value of fastest successful promise even if faster promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › resolves with value of fastest successful promise even if faster promises fail

    TypeError: callback is not a function

       5 |
       6 |   const createCallbackFn = (speed) => (value, callback) =>
    >  7 |     setTimeout(() => callback(null, value), speed);
         |                      ^
       8 |   const createFailedCallback = (speed) => (_, callback) =>
       9 |     setTimeout(() => callback(failedCallback), speed);
      10 |

      at Timeout.callback [as _onTimeout] (promises.spec.js:7:22)

  ● promises › any › resolves with value of fastest successful promise even if faster promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      196 |     });
      197 |
    > 198 |     test('resolves with value of fastest successful promise even if faster promises fail', () => {
          |     ^
      199 |       const SLOWEST = 'SLOWEST';
      200 |       return expect(
      201 |         any([failedPromise(null), slowestPromise(SLOWEST)]),

      at test (promises.spec.js:198:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

  ● promises › any › rejects with array of errors if all promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › rejects with array of errors if all promises fail

    TypeError: callback is not a function

       7 |     setTimeout(() => callback(null, value), speed);
       8 |   const createFailedCallback = (speed) => (_, callback) =>
    >  9 |     setTimeout(() => callback(failedCallback), speed);
         |                      ^
      10 |
      11 |   const slowestCallbackFn = createCallbackFn(20);
      12 |   const slowerCallbackFn = createCallbackFn(10);

      at Timeout.callback [as _onTimeout] (promises.spec.js:9:22)

  ● promises › any › rejects with array of errors if all promises fail

    thrown: "Exceeded timeout of 5000 ms for a test.
    Add a timeout value to this test to increase the timeout, if this is a long-running test. See https://jestjs.io/docs/api#testname-fn-timeout."

      203 |     });
      204 |
    > 205 |     test('rejects with array of errors if all promises fail', () => {
          |     ^
      206 |       return expect(
      207 |         any([failedPromise(null), failedPromise(null)]),
      208 |       ).rejects.toEqual([failedCallback, failedCallback]);

      at test (promises.spec.js:205:5)
      at describe (promises.spec.js:160:3)
      at Object.describe (promises.spec.js:3:1)

Test Suites: 1 failed, 1 total
Tests:       17 failed, 10 passed, 27 total
Snapshots:   0 total
Time:        66.566 s, estimated 67 s
Ran all test suites matching /.\/LICENSE|.\/babel.config.js|.\/node_modules|.\/package-lock.json|.\/package.json|.\/promises.js|.\/promises.spec.js/i.

```