
# aider chat started at 2026-11-19 13:47:34

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added AffineCipher.java to the chat.  

#### # Instructions  
####   
#### Create an implementation of the affine cipher, an ancient encryption system created in the Middle East.  
####   
#### The affine cipher is a type of monoalphabetic substitution cipher.  
#### Each character is mapped to its numeric equivalent, encrypted with a mathematical function and then converted to the letter relating to its new numeric value.  
#### Although all monoalphabetic ciphers are weak, the affine cipher is much stronger than the atbash cipher, because it has many more keys.  
####   
#### [//]: # " monoalphabetic as spelled by Merriam-Webster, compare to polyalphabetic "  
####   
#### ## Encryption  
####   
#### The encryption function is:  
####   
#### ```text  
#### E(x) = (ai + b) mod m  
#### ```  
####   
#### Where:  
####   
#### - `i` is the letter's index from `0` to the length of the alphabet - 1.  
#### - `m` is the length of the alphabet.  
####   For the Roman alphabet `m` is `26`.  
#### - `a` and `b` are integers which make up the encryption key.  
####   
#### Values `a` and `m` must be _coprime_ (or, _relatively prime_) for automatic decryption to succeed, i.e., they have number `1` as their only common factor (more information can be found in the [Wikipedia article about coprime integers][coprime-integers]).  
#### In case `a` is not coprime to `m`, your program should indicate that this is an error.  
#### Otherwise it should encrypt or decrypt with the provided key.  
####   
#### For the purpose of this exercise, digits are valid input but they are not encrypted.  
#### Spaces and punctuation characters are excluded.  
#### Ciphertext is written out in groups of fixed length separated by space, the traditional group size being `5` letters.  
#### This is to make it harder to guess encrypted text based on word boundaries.  
####   
#### ## Decryption  
####   
#### The decryption function is:  
####   
#### ```text  
#### D(y) = (a^-1)(y - b) mod m  
#### ```  
####   
#### Where:  
####   
#### - `y` is the numeric value of an encrypted letter, i.e., `y = E(x)`  
#### - it is important to note that `a^-1` is the modular multiplicative inverse (MMI) of `a mod m`  
#### - the modular multiplicative inverse only exists if `a` and `m` are coprime.  
####   
#### The MMI of `a` is `x` such that the remainder after dividing `ax` by `m` is `1`:  
####   
#### ```text  
#### ax mod m = 1  
#### ```  
####   
#### More information regarding how to find a Modular Multiplicative Inverse and what it means can be found in the [related Wikipedia article][mmi].  
####   
#### ## General Examples  
####   
#### - Encrypting `"test"` gives `"ybty"` with the key `a = 5`, `b = 7`  
#### - Decrypting `"ybty"` gives `"test"` with the key `a = 5`, `b = 7`  
#### - Decrypting `"ybty"` gives `"lqul"` with the wrong key `a = 11`, `b = 7`  
#### - Decrypting `"kqlfd jzvgy tpaet icdhm rtwly kqlon ubstx"` gives `"thequickbrownfoxjumpsoverthelazydog"` with the key `a = 19`, `b = 13`  
#### - Encrypting `"test"` with the key `a = 18`, `b = 13` is an error because `18` and `26` are not coprime  
####   
#### ## Example of finding a Modular Multiplicative Inverse (MMI)  
####   
#### Finding MMI for `a = 15`:  
####   
#### - `(15 * x) mod 26 = 1`  
#### - `(15 * 7) mod 26 = 1`, ie. `105 mod 26 = 1`  
#### - `7` is the MMI of `15 mod 26`  
####   
#### [mmi]: https://en.wikipedia.org/wiki/Modular_multiplicative_inverse  
#### [coprime-integers]: https://en.wikipedia.org/wiki/Coprime_integers  
#### # Instructions append  
####   
#### Please notice that the `%` operator is not equivalent to the one described in the problem description  
#### ([see Wikipedia entry for Modulo operation](https://en.wikipedia.org/wiki/Modulo_operation)).  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: AffineCipher.java  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

AffineCipher.java
```java
import java.util.stream.Collectors;
import java.util.stream.IntStream;

public class AffineCipher {
    
    public String encode(String text, int coefficient1, int coefficient2){
        if (!isCoprime(coefficient1, 26)) {
            throw new IllegalArgumentException("Error: key A and size of alphabet M must be coprime.");
        }

        String cleaned = text.toLowerCase().chars()
                .filter(c -> Character.isLetterOrDigit(c))
                .mapToObj(c -> (char) c)
                .collect(Collectors.joining());

        StringBuilder result = new StringBuilder();
        for (char c : cleaned.toCharArray()) {
            if (Character.isDigit(c)) {
                result.append(c);
            } else {
                int i = c - 'a';
                int encrypted = (coefficient1 * i + coefficient2) % 26;
                // Ensure positive result
                if (encrypted < 0) {
                    encrypted += 26;
                }
                result.append((char) (encrypted + 'a'));
            }
        }

        // Group into chunks of 5
        String encoded = result.toString();
        StringBuilder grouped = new StringBuilder();
        for (int i = 0; i < encoded.length(); i++) {
            if (i > 0 && i % 5 == 0) {
                grouped.append(" ");
            }
            grouped.append(encoded.charAt(i));
        }
        
        return grouped.toString();
    }

    public String decode(String text, int coefficient1, int coefficient2){
        if (!isCoprime(coefficient1, 26)) {
            throw new IllegalArgumentException("Error: key A and size of alphabet M must be coprime.");
        }

        int mmi = modInverse(coefficient1, 26);
        
        String cleaned = text.toLowerCase().chars()
                .filter(c -> Character.isLetterOrDigit(c))
                .mapToObj(c -> (char) c)
                .collect(Collectors.joining());

        StringBuilder result = new StringBuilder();
        for (char c : cleaned.toCharArray()) {
            if (Character.isDigit(c)) {
                result.append(c);
            } else {
                int y = c - 'a';
                int decrypted = (mmi * (y - coefficient2)) % 26;
                // Ensure positive result
                if (decrypted < 0) {
                    decrypted += 26;
                }
                result.append((char) (decrypted + 'a'));
            }
        }
        
        return result.toString();
    }

    private boolean isCoprime(int a, int m) {
        return gcd(Math.abs(a), m) == 1;
    }

    private int gcd(int a, int b) {
        while (b != 0) {
            int temp = b;
            b = a % b;
            a = temp;
        }
        return a;
    }

    private int modInverse(int a, int m) {
        a = a % m;
        for (int x = 1; x < m; x++) {
            if ((a * x) % m == 1) {
                return x;
            }
        }
        throw new IllegalArgumentException("Modular inverse does not exist");
    }
}
```

> Tokens: 1.7k sent, 753 received.  
> Applied edit to AffineCipher.java  
```

> Task :compileJava FAILED
affine-cipher/src/main/java/AffineCipher.java:14: error: no suitable method found for collect(Collector<CharSequence,CAP#1,String>)
                .collect(Collectors.joining());
                ^
    method Stream.<R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super Character>,BiConsumer<R#1,R#1>) is not applicable
      (cannot infer type-variable(s) R#1
        (actual and formal argument lists differ in length))
    method Stream.<R#2,A>collect(Collector<? super Character,A,R#2>) is not applicable
      (cannot infer type-variable(s) R#2,A
        (argument mismatch; Collector<CharSequence,CAP#2,String> cannot be converted to Collector<? super Character,A,R#2>))
  where R#1,T,R#2,A are type-variables:
    R#1 extends Object declared in method <R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super T>,BiConsumer<R#1,R#1>)
    T extends Object declared in interface Stream
    R#2 extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)
    A extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)
  where CAP#1,CAP#2 are fresh type-variables:
    CAP#1 extends Object from capture of ?
    CAP#2 extends Object from capture of ?
affine-cipher/src/main/java/AffineCipher.java:54: error: no suitable method found for collect(Collector<CharSequence,CAP#1,String>)
                .collect(Collectors.joining());
                ^
    method Stream.<R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super Character>,BiConsumer<R#1,R#1>) is not applicable
      (cannot infer type-variable(s) R#1
        (actual and formal argument lists differ in length))
    method Stream.<R#2,A>collect(Collector<? super Character,A,R#2>) is not applicable
      (cannot infer type-variable(s) R#2,A
        (argument mismatch; Collector<CharSequence,CAP#2,String> cannot be converted to Collector<? super Character,A,R#2>))
  where R#1,T,R#2,A are type-variables:
    R#1 extends Object declared in method <R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super T>,BiConsumer<R#1,R#1>)
    T extends Object declared in interface Stream
    R#2 extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)
    A extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)
  where CAP#1,CAP#2 are fresh type-variables:
    CAP#1 extends Object from capture of ?
    CAP#2 extends Object from capture of ?
2 errors

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':compileJava'.
> Compilation failed; see the compiler error output for details.

* Try:
> Run with --info option to get more log output.
> Run with --scan to get full insights.

BUILD FAILED in 654ms
1 actionable task: 1 executed

```
####   
#### > Task :compileJava FAILED  
#### affine-cipher/src/main/java/AffineCipher.java:14: error: no suitable method found for collect(Collector<CharSequence,CAP#1,String>)  
####                 .collect(Collectors.joining());  
####                 ^  
####     method Stream.<R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super Character>,BiConsumer<R#1,R#1>) is not applicable  
####       (cannot infer type-variable(s) R#1  
####         (actual and formal argument lists differ in length))  
####     method Stream.<R#2,A>collect(Collector<? super Character,A,R#2>) is not applicable  
####       (cannot infer type-variable(s) R#2,A  
####         (argument mismatch; Collector<CharSequence,CAP#2,String> cannot be converted to Collector<? super Character,A,R#2>))  
####   where R#1,T,R#2,A are type-variables:  
####     R#1 extends Object declared in method <R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super T>,BiConsumer<R#1,R#1>)  
####     T extends Object declared in interface Stream  
####     R#2 extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)  
####     A extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)  
####   where CAP#1,CAP#2 are fresh type-variables:  
####     CAP#1 extends Object from capture of ?  
####     CAP#2 extends Object from capture of ?  
#### affine-cipher/src/main/java/AffineCipher.java:54: error: no suitable method found for collect(Collector<CharSequence,CAP#1,String>)  
####                 .collect(Collectors.joining());  
####                 ^  
####     method Stream.<R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super Character>,BiConsumer<R#1,R#1>) is not applicable  
####       (cannot infer type-variable(s) R#1  
####         (actual and formal argument lists differ in length))  
####     method Stream.<R#2,A>collect(Collector<? super Character,A,R#2>) is not applicable  
####       (cannot infer type-variable(s) R#2,A  
####         (argument mismatch; Collector<CharSequence,CAP#2,String> cannot be converted to Collector<? super Character,A,R#2>))  
####   where R#1,T,R#2,A are type-variables:  
####     R#1 extends Object declared in method <R#1>collect(Supplier<R#1>,BiConsumer<R#1,? super T>,BiConsumer<R#1,R#1>)  
####     T extends Object declared in interface Stream  
####     R#2 extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)  
####     A extends Object declared in method <R#2,A>collect(Collector<? super T,A,R#2>)  
####   where CAP#1,CAP#2 are fresh type-variables:  
####     CAP#1 extends Object from capture of ?  
####     CAP#2 extends Object from capture of ?  
#### 2 errors  
####   
#### FAILURE: Build failed with an exception.  
####   
#### * What went wrong:  
#### Execution failed for task ':compileJava'.  
#### > Compilation failed; see the compiler error output for details.  
####   
#### * Try:  
#### > Run with --info option to get more log output.  
#### > Run with --scan to get full insights.  
####   
#### BUILD FAILED in 654ms  
#### 1 actionable task: 1 executed  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in AffineCipher.java to resolve the errors.  

To fix the compilation errors, we need to address the type mismatch in the stream processing. The `text.toLowerCase().chars()` returns an `IntStream`, but `mapToObj(c -> (char) c)` returns a `Stream<Character>`. `Collectors.joining()` expects a `Stream<String>` or similar, not `Stream<Character>`.

We can fix this by mapping the `int` values directly to `String` representations of the characters, or by using `StringBuilder` within the stream reduction, or simply iterating manually which is often cleaner for this specific logic. Given the structure, replacing the stream-based cleaning with a simple loop or fixing the stream to produce Strings is best.

I will replace the stream-based cleaning logic with a simpler loop that builds a `StringBuilder` for the cleaned text, avoiding the complex stream type issues entirely and making the code more robust.

Here is the updated `AffineCipher.java`:

AffineCipher.java
```java
import java.util.stream.Collectors;
import java.util.stream.IntStream;

public class AffineCipher {
    
    public String encode(String text, int coefficient1, int coefficient2){
        if (!isCoprime(coefficient1, 26)) {
            throw new IllegalArgumentException("Error: key A and size of alphabet M must be coprime.");
        }

        StringBuilder cleaned = new StringBuilder();
        for (char c : text.toLowerCase().toCharArray()) {
            if (Character.isLetterOrDigit(c)) {
                cleaned.append(c);
            }
        }

        StringBuilder result = new StringBuilder();
        for (char c : cleaned.toString().toCharArray()) {
            if (Character.isDigit(c)) {
                result.append(c);
            } else {
                int i = c - 'a';
                int encrypted = (coefficient1 * i + coefficient2) % 26;
                // Ensure positive result
                if (encrypted < 0) {
                    encrypted += 26;
                }
                result.append((char) (encrypted + 'a'));
            }
        }

        // Group into chunks of 5
        String encoded = result.toString();
        StringBuilder grouped = new StringBuilder();
        for (int i = 0; i < encoded.length(); i++) {
            if (i > 0 && i % 5 == 0) {
                grouped.append(" ");
            }
            grouped.append(encoded.charAt(i));
        }
        
        return grouped.toString();
    }

    public String decode(String text, int coefficient1, int coefficient2){
        if (!isCoprime(coefficient1, 26)) {
            throw new IllegalArgumentException("Error: key A and size of alphabet M must be coprime.");
        }

        int mmi = modInverse(coefficient1, 26);
        
        StringBuilder cleaned = new StringBuilder();
        for (char c : text.toLowerCase().toCharArray()) {
            if (Character.isLetterOrDigit(c)) {
                cleaned.append(c);
            }
        }

        StringBuilder result = new StringBuilder();
        for (char c : cleaned.toString().toCharArray()) {
            if (Character.isDigit(c)) {
                result.append(c);
            } else {
                int y = c - 'a';
                int decrypted = (mmi * (y - coefficient2)) % 26;
                // Ensure positive result
                if (decrypted < 0) {
                    decrypted += 26;
                }
                result.append((char) (decrypted + 'a'));
            }
        }
        
        return result.toString();
    }

    private boolean isCoprime(int a, int m) {
        return gcd(Math.abs(a), m) == 1;
    }

    private int gcd(int a, int b) {
        while (b != 0) {
            int temp = b;
            b = a % b;
            a = temp;
        }
        return a;
    }

    private int modInverse(int a, int m) {
        a = a % m;
        for (int x = 1; x < m; x++) {
            if ((a * x) % m == 1) {
                return x;
            }
        }
        throw new IllegalArgumentException("Modular inverse does not exist");
    }
}
```

> Tokens: 4.0k sent, 953 received.  
> Applied edit to AffineCipher.java  
```
> Task :compileJava
> Task :processResources NO-SOURCE
> Task :classes
> Task :compileTestJava
> Task :processTestResources NO-SOURCE
> Task :testClasses

> Task :test FAILED

AffineCipherTest > testEncodeOMG() PASSED

AffineCipherTest > testEncodeYes() PASSED

AffineCipherTest > testDecodeWithNoSpaces() PASSED

AffineCipherTest > testEncodeMindBlowingly() PASSED

AffineCipherTest > testEncodeNo() PASSED

AffineCipherTest > testDecodeWithTooManySpaces() PASSED

AffineCipherTest > testDecodeSentence() PASSED

AffineCipherTest > testEncodeAllTheLetters() PASSED

AffineCipherTest > testDecodeNumbers() PASSED

AffineCipherTest > testDecodeExercism() PASSED

AffineCipherTest > testEncodeDeepThought() PASSED

AffineCipherTest > testDecodeThrowsMeaningfulException() FAILED
    org.opentest4j.AssertionFailedError: 
    Expecting message to be:
      "Error: keyA and alphabet size must be coprime."
    but was:
      "Error: key A and size of alphabet M must be coprime."

    Throwable that failed the check:

    java.lang.IllegalArgumentException: Error: key A and size of alphabet M must be coprime.
    	at AffineCipher.decode(AffineCipher.java:48)
    	at AffineCipherTest.lambda$testDecodeThrowsMeaningfulException$1(AffineCipherTest.java:101)
    	at org.assertj.core.api.ThrowableAssert.catchThrowable(ThrowableAssert.java:63)
    	at org.assertj.core.api.ThrowableTypeAssert.isThrownBy(ThrowableTypeAssert.java:59)
    	at AffineCipherTest.testDecodeThrowsMeaningfulException(AffineCipherTest.java:101)
    	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)
    	at java.base/java.lang.reflect.Method.invoke(Method.java:580)
    	at org.junit.platform.commons.util.ReflectionUtils.invokeMethod(ReflectionUtils.java:728)
    	at org.junit.jupiter.engine.execution.MethodInvocation.proceed(MethodInvocation.java:60)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$ValidatingInvocation.proceed(InvocationInterceptorChain.java:131)
    	at org.junit.jupiter.engine.extension.TimeoutExtension.intercept(TimeoutExtension.java:156)
    	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestableMethod(TimeoutExtension.java:147)
    	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestMethod(TimeoutExtension.java:86)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker$ReflectiveInterceptorCall.lambda$ofVoidMethod$0(InterceptingExecutableInvoker.java:103)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.lambda$invoke$0(InterceptingExecutableInvoker.java:93)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$InterceptedInvocation.proceed(InvocationInterceptorChain.java:106)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.proceed(InvocationInterceptorChain.java:64)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.chainAndInvoke(InvocationInterceptorChain.java:45)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.invoke(InvocationInterceptorChain.java:37)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:92)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:86)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.lambda$invokeTestMethod$7(TestMethodTestDescriptor.java:218)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.invokeTestMethod(TestMethodTestDescriptor.java:214)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:139)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:69)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:151)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)
    	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)
    	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)
    	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)
    	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)
    	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)
    	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)
    	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)
    	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.submit(SameThreadHierarchicalTestExecutorService.java:35)
    	at org.junit.platform.engine.support.hierarchical.HierarchicalTestExecutor.execute(HierarchicalTestExecutor.java:57)
    	at org.junit.platform.engine.support.hierarchical.HierarchicalTestEngine.execute(HierarchicalTestEngine.java:54)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:107)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:88)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.lambda$execute$0(EngineExecutionOrchestrator.java:54)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.withInterceptedStreams(EngineExecutionOrchestrator.java:67)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:52)
    	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:114)
    	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:86)
    	at org.junit.platform.launcher.core.DefaultLauncherSession$DelegatingLauncher.execute(DefaultLauncherSession.java:86)
    	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.processAllTestClasses(JUnitPlatformTestClassProcessor.java:119)
    	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.access$000(JUnitPlatformTestClassProcessor.java:94)
    	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor.stop(JUnitPlatformTestClassProcessor.java:89)
    	at org.gradle.api.internal.tasks.testing.SuiteTestClassProcessor.stop(SuiteTestClassProcessor.java:62)
    	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)
    	at java.base/java.lang.reflect.Method.invoke(Method.java:580)
    	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:36)
    	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:24)
    	at org.gradle.internal.dispatch.ContextClassLoaderDispatch.dispatch(ContextClassLoaderDispatch.java:33)
    	at org.gradle.internal.dispatch.ProxyDispatchAdapter$DispatchingInvocationHandler.invoke(ProxyDispatchAdapter.java:94)
    	at jdk.proxy1/jdk.proxy1.$Proxy2.stop(Unknown Source)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker$3.run(TestWorker.java:193)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker.executeAndMaintainThreadName(TestWorker.java:129)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:100)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:60)
    	at org.gradle.process.internal.worker.child.ActionExecutionWorker.execute(ActionExecutionWorker.java:56)
    	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:113)
    	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:65)
    	at worker.org.gradle.process.internal.worker.GradleWorkerMain.run(GradleWorkerMain.java:69)
    	at worker.org.gradle.process.internal.worker.GradleWorkerMain.main(GradleWorkerMain.java:74)
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//AffineCipherTest.testDecodeThrowsMeaningfulException(AffineCipherTest.java:102)

AffineCipherTest > testDecodeAllTheLetters() PASSED

AffineCipherTest > testEncodeNumbers() PASSED

AffineCipherTest > testEncodeThrowsMeaningfulException() FAILED
    org.opentest4j.AssertionFailedError: 
    Expecting message to be:
      "Error: keyA and alphabet size must be coprime."
    but was:
      "Error: key A and size of alphabet M must be coprime."

    Throwable that failed the check:

    java.lang.IllegalArgumentException: Error: key A and size of alphabet M must be coprime.
    	at AffineCipher.encode(AffineCipher.java:8)
    	at AffineCipherTest.lambda$testEncodeThrowsMeaningfulException$0(AffineCipherTest.java:58)
    	at org.assertj.core.api.ThrowableAssert.catchThrowable(ThrowableAssert.java:63)
    	at org.assertj.core.api.ThrowableTypeAssert.isThrownBy(ThrowableTypeAssert.java:59)
    	at AffineCipherTest.testEncodeThrowsMeaningfulException(AffineCipherTest.java:58)
    	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)
    	at java.base/java.lang.reflect.Method.invoke(Method.java:580)
    	at org.junit.platform.commons.util.ReflectionUtils.invokeMethod(ReflectionUtils.java:728)
    	at org.junit.jupiter.engine.execution.MethodInvocation.proceed(MethodInvocation.java:60)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$ValidatingInvocation.proceed(InvocationInterceptorChain.java:131)
    	at org.junit.jupiter.engine.extension.TimeoutExtension.intercept(TimeoutExtension.java:156)
    	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestableMethod(TimeoutExtension.java:147)
    	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestMethod(TimeoutExtension.java:86)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker$ReflectiveInterceptorCall.lambda$ofVoidMethod$0(InterceptingExecutableInvoker.java:103)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.lambda$invoke$0(InterceptingExecutableInvoker.java:93)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$InterceptedInvocation.proceed(InvocationInterceptorChain.java:106)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.proceed(InvocationInterceptorChain.java:64)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.chainAndInvoke(InvocationInterceptorChain.java:45)
    	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.invoke(InvocationInterceptorChain.java:37)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:92)
    	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:86)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.lambda$invokeTestMethod$7(TestMethodTestDescriptor.java:218)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.invokeTestMethod(TestMethodTestDescriptor.java:214)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:139)
    	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:69)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:151)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)
    	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)
    	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)
    	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)
    	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)
    	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)
    	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)
    	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)
    	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)
    	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)
    	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.submit(SameThreadHierarchicalTestExecutorService.java:35)
    	at org.junit.platform.engine.support.hierarchical.HierarchicalTestExecutor.execute(HierarchicalTestExecutor.java:57)
    	at org.junit.platform.engine.support.hierarchical.HierarchicalTestEngine.execute(HierarchicalTestEngine.java:54)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:107)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:88)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.lambda$execute$0(EngineExecutionOrchestrator.java:54)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.withInterceptedStreams(EngineExecutionOrchestrator.java:67)
    	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:52)
    	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:114)
    	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:86)
    	at org.junit.platform.launcher.core.DefaultLauncherSession$DelegatingLauncher.execute(DefaultLauncherSession.java:86)
    	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.processAllTestClasses(JUnitPlatformTestClassProcessor.java:119)
    	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.access$000(JUnitPlatformTestClassProcessor.java:94)
    	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor.stop(JUnitPlatformTestClassProcessor.java:89)
    	at org.gradle.api.internal.tasks.testing.SuiteTestClassProcessor.stop(SuiteTestClassProcessor.java:62)
    	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)
    	at java.base/java.lang.reflect.Method.invoke(Method.java:580)
    	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:36)
    	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:24)
    	at org.gradle.internal.dispatch.ContextClassLoaderDispatch.dispatch(ContextClassLoaderDispatch.java:33)
    	at org.gradle.internal.dispatch.ProxyDispatchAdapter$DispatchingInvocationHandler.invoke(ProxyDispatchAdapter.java:94)
    	at jdk.proxy1/jdk.proxy1.$Proxy2.stop(Unknown Source)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker$3.run(TestWorker.java:193)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker.executeAndMaintainThreadName(TestWorker.java:129)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:100)
    	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:60)
    	at org.gradle.process.internal.worker.child.ActionExecutionWorker.execute(ActionExecutionWorker.java:56)
    	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:113)
    	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:65)
    	at worker.org.gradle.process.internal.worker.GradleWorkerMain.run(GradleWorkerMain.java:69)
    	at worker.org.gradle.process.internal.worker.GradleWorkerMain.main(GradleWorkerMain.java:74)
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//AffineCipherTest.testEncodeThrowsMeaningfulException(AffineCipherTest.java:59)

AffineCipherTest > testEncodeO_M_G() PASSED

16 tests completed, 2 failed

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':test'.
> There were failing tests. See the report at: file://affine-cipher/build/reports/tests/test/index.html

* Try:
> Run with --scan to get full insights.

Deprecated Gradle features were used in this build, making it incompatible with Gradle 9.0.

You can use '--warning-mode all' to show the individual deprecation warnings and determine if they come from your own scripts or plugins.

For more on this, please refer to https://docs.gradle.org/8.7/userguide/command_line_interface.html#sec:command_line_warnings in the Gradle documentation.

BUILD FAILED in 1s
3 actionable tasks: 3 executed

```