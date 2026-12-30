
# aider chat started at 2026-11-19 14:08:11

> Aider v0.86.3.dev+less  
> Model: openai/qwen3.6-35b-a3b with whole edit format  
> Git repo: none  
> Repo-map: disabled  
> Added VariableLengthQuantity.java to the chat.  

#### # Instructions  
####   
#### Implement variable length quantity encoding and decoding.  
####   
#### The goal of this exercise is to implement [VLQ][vlq] encoding/decoding.  
####   
#### In short, the goal of this encoding is to encode integer values in a way that would save bytes.  
#### Only the first 7 bits of each byte are significant (right-justified; sort of like an ASCII byte).  
#### So, if you have a 32-bit value, you have to unpack it into a series of 7-bit bytes.  
#### Of course, you will have a variable number of bytes depending upon your integer.  
#### To indicate which is the last byte of the series, you leave bit #7 clear.  
#### In all of the preceding bytes, you set bit #7.  
####   
#### So, if an integer is between `0-127`, it can be represented as one byte.  
#### Although VLQ can deal with numbers of arbitrary sizes, for this exercise we will restrict ourselves to only numbers that fit in a 32-bit unsigned integer.  
#### Here are examples of integers as 32-bit values, and the variable length quantities that they translate to:  
####   
#### ```text  
####  NUMBER        VARIABLE QUANTITY  
#### 00000000              00  
#### 00000040              40  
#### 0000007F              7F  
#### 00000080             81 00  
#### 00002000             C0 00  
#### 00003FFF             FF 7F  
#### 00004000           81 80 00  
#### 00100000           C0 80 00  
#### 001FFFFF           FF FF 7F  
#### 00200000          81 80 80 00  
#### 08000000          C0 80 80 00  
#### 0FFFFFFF          FF FF FF 7F  
#### ```  
####   
#### [vlq]: https://en.wikipedia.org/wiki/Variable-length_quantity  
####   
#### ####  
####   
#### Use the above instructions to modify the supplied files: VariableLengthQuantity.java  
#### Don't change the names of existing functions or classes, as they may be referenced from other code like unit tests, etc.  
#### Only use standard libraries, don't suggest installing any packages.  

VariableLengthQuantity.java
```java
import java.util.List;
import java.util.ArrayList;
import java.util.Collections;

class VariableLengthQuantity {

    List<String> encode(List<Long> numbers) {
        List<String> encoded = new ArrayList<>();
        for (Long number : numbers) {
            encoded.addAll(encodeSingle(number));
        }
        return encoded;
    }

    List<String> decode(List<Long> bytes) {
        List<String> decoded = new ArrayList<>();
        long accumulator = 0;
        boolean incompleteSequence = false;

        for (Long b : bytes) {
            if (b < 0 || b > 255) {
                throw new IllegalArgumentException("Invalid byte value");
            }
            
            int byteVal = b.intValue();
            boolean isLast = (byteVal & 0x80) == 0;
            int dataBits = byteVal & 0x7F;

            accumulator = (accumulator << 7) | dataBits;

            if (isLast) {
                decoded.add(String.format("%08X", accumulator));
                accumulator = 0;
                incompleteSequence = false;
            } else {
                incompleteSequence = true;
            }
        }

        if (incompleteSequence) {
            throw new IllegalArgumentException("Incomplete sequence");
        }

        return decoded;
    }

    private List<String> encodeSingle(Long number) {
        if (number < 0) {
            throw new IllegalArgumentException("Negative values are not supported");
        }
        
        List<String> parts = new ArrayList<>();
        if (number == 0) {
            parts.add("00");
            return parts;
        }

        // We need to extract 7-bit chunks from the number.
        // Since we need to output MSB first, we can collect them in reverse order or use recursion/stack.
        // Or simply shift right and mask.
        
        long n = number;
        List<Integer> chunks = new ArrayList<>();
        while (n > 0) {
            chunks.add((int)(n & 0x7F));
            n >>>= 7;
        }
        
        // chunks are in LSB to MSB order. We need to output MSB to LSB.
        // The MSB chunk is the last one added to chunks.
        // For the MSB chunk, the continuation bit (bit 7) should be 0.
        // For all other chunks, the continuation bit should be 1.
        
        Collections.reverse(chunks);
        
        for (int i = 0; i < chunks.size(); i++) {
            int chunk = chunks.get(i);
            if (i < chunks.size() - 1) {
                chunk |= 0x80; // Set continuation bit
            }
            parts.add(String.format("%02X", chunk));
        }
        
        return parts;
    }
}
```

> Tokens: 1.3k sent, 656 received.  
> Applied edit to VariableLengthQuantity.java  
```
> Task :compileJava
> Task :processResources NO-SOURCE
> Task :classes
> Task :compileTestJava
> Task :processTestResources NO-SOURCE
> Task :testClasses

> Task :test FAILED

VariableLengthQuantityTest > testLargestDoubleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xff", "0x7f"]
     but was: ["FF", "7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestDoubleByte(VariableLengthQuantityTest.java:60)

VariableLengthQuantityTest > testLargestTripleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xff", "0xff", "0x7f"]
     but was: ["FF", "FF", "7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestTripleByte(VariableLengthQuantityTest.java:84)

VariableLengthQuantityTest > testLargestSingleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x7f"]
     but was: ["7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestSingleByte(VariableLengthQuantityTest.java:36)

VariableLengthQuantityTest > testArbitraryDoubleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xc0", "0x0"]
     but was: ["C0", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryDoubleByte(VariableLengthQuantityTest.java:52)

VariableLengthQuantityTest > testSmallestDoubleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x0"]
     but was: ["81", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestDoubleByte(VariableLengthQuantityTest.java:44)

VariableLengthQuantityTest > testArbitraryTripleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xc0", "0x80", "0x0"]
     but was: ["C0", "80", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryTripleByte(VariableLengthQuantityTest.java:76)

VariableLengthQuantityTest > testSmallestTripleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x0"]
     but was: ["81", "80", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestTripleByte(VariableLengthQuantityTest.java:68)

VariableLengthQuantityTest > testArbitrarySingleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x40"]
     but was: ["40"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitrarySingleByte(VariableLengthQuantityTest.java:28)

VariableLengthQuantityTest > testMaximum32BitIntegerInput() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x8f", "0xff", "0xff", "0xff", "0x7f"]
     but was: ["8F", "FF", "FF", "FF", "7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testMaximum32BitIntegerInput(VariableLengthQuantityTest.java:132)

VariableLengthQuantityTest > testDecodeMultipleBytes() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x2000", "0x123456", "0xfffffff", "0x0", "0x3fff", "0x4000"]
     but was: ["00002000", "00123456", "0FFFFFFF", "00000000", "00003FFF", "00004000"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testDecodeMultipleBytes(VariableLengthQuantityTest.java:230)

VariableLengthQuantityTest > testTwoSingleByteValues() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x40", "0x7f"]
     but was: ["40", "7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testTwoSingleByteValues(VariableLengthQuantityTest.java:140)

VariableLengthQuantityTest > testZero() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x0"]
     but was: ["00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testZero(VariableLengthQuantityTest.java:20)

VariableLengthQuantityTest > testDecodeFourBytes() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x200000"]
     but was: ["00200000"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testDecodeFourBytes(VariableLengthQuantityTest.java:192)

VariableLengthQuantityTest > testCannotDecodeIncompleteSequence() FAILED
    org.opentest4j.AssertionFailedError: 
    Expecting message to be:
      "Invalid variable-length quantity encoding"
    but was:
      "Incomplete sequence"

    Throwable that failed the check:

    java.lang.IllegalArgumentException: Incomplete sequence
    	at VariableLengthQuantity.decode(VariableLengthQuantity.java:41)
    	at VariableLengthQuantityTest.lambda$testCannotDecodeIncompleteSequence$0(VariableLengthQuantityTest.java:208)
    	at org.assertj.core.api.ThrowableAssert.catchThrowable(ThrowableAssert.java:63)
    	at org.assertj.core.api.ThrowableTypeAssert.isThrownBy(ThrowableTypeAssert.java:59)
    	at VariableLengthQuantityTest.testCannotDecodeIncompleteSequence(VariableLengthQuantityTest.java:208)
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
        at app//VariableLengthQuantityTest.testCannotDecodeIncompleteSequence(VariableLengthQuantityTest.java:209)

VariableLengthQuantityTest > testDecodeTwoBytes() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x2000"]
     but was: ["00002000"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testDecodeTwoBytes(VariableLengthQuantityTest.java:176)

VariableLengthQuantityTest > testManyMultiByteValues() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: 
      ["0xc0",
          "0x0",
          "0xc8",
          "0xe8",
          "0x56",
          "0xff",
          "0xff",
          "0xff",
          "0x7f",
          "0x0",
          "0xff",
          "0x7f",
          "0x81",
          "0x80",
          "0x0"]
     but was: 
      ["C0",
          "00",
          "C8",
          "E8",
          "56",
          "FF",
          "FF",
          "FF",
          "7F",
          "00",
          "FF",
          "7F",
          "81",
          "80",
          "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testManyMultiByteValues(VariableLengthQuantityTest.java:160)

VariableLengthQuantityTest > testTwoMultiByteValues() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x0", "0xc8", "0xe8", "0x56"]
     but was: ["81", "80", "00", "C8", "E8", "56"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testTwoMultiByteValues(VariableLengthQuantityTest.java:148)

VariableLengthQuantityTest > testDecodeThreeBytes() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x1fffff"]
     but was: ["001FFFFF"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testDecodeThreeBytes(VariableLengthQuantityTest.java:184)

VariableLengthQuantityTest > testArbitraryQuadrupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xc0", "0x80", "0x80", "0x0"]
     but was: ["C0", "80", "80", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryQuadrupleByte(VariableLengthQuantityTest.java:100)

VariableLengthQuantityTest > testSmallestQuadrupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x80", "0x0"]
     but was: ["81", "80", "80", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestQuadrupleByte(VariableLengthQuantityTest.java:92)

VariableLengthQuantityTest > testDecodeOneByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x7f"]
     but was: ["0000007F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testDecodeOneByte(VariableLengthQuantityTest.java:168)

VariableLengthQuantityTest > testCannotDecodeIncompleteSequenceEvenIfValueIsZero() FAILED
    org.opentest4j.AssertionFailedError: 
    Expecting message to be:
      "Invalid variable-length quantity encoding"
    but was:
      "Incomplete sequence"

    Throwable that failed the check:

    java.lang.IllegalArgumentException: Incomplete sequence
    	at VariableLengthQuantity.decode(VariableLengthQuantity.java:41)
    	at VariableLengthQuantityTest.lambda$testCannotDecodeIncompleteSequenceEvenIfValueIsZero$1(VariableLengthQuantityTest.java:217)
    	at org.assertj.core.api.ThrowableAssert.catchThrowable(ThrowableAssert.java:63)
    	at org.assertj.core.api.ThrowableTypeAssert.isThrownBy(ThrowableTypeAssert.java:59)
    	at VariableLengthQuantityTest.testCannotDecodeIncompleteSequenceEvenIfValueIsZero(VariableLengthQuantityTest.java:217)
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
        at app//VariableLengthQuantityTest.testCannotDecodeIncompleteSequenceEvenIfValueIsZero(VariableLengthQuantityTest.java:218)

VariableLengthQuantityTest > testLargestQuadrupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xff", "0xff", "0xff", "0x7f"]
     but was: ["FF", "FF", "FF", "7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestQuadrupleByte(VariableLengthQuantityTest.java:108)

VariableLengthQuantityTest > testDecodeMaximum32BitInteger() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xffffffff"]
     but was: ["FFFFFFFF"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testDecodeMaximum32BitInteger(VariableLengthQuantityTest.java:200)

VariableLengthQuantityTest > testArbitraryQuintupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x8f", "0xf8", "0x80", "0x80", "0x0"]
     but was: ["8F", "F8", "80", "80", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryQuintupleByte(VariableLengthQuantityTest.java:124)

VariableLengthQuantityTest > testSmallestQuintupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x80", "0x80", "0x0"]
     but was: ["81", "80", "80", "80", "00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestQuintupleByte(VariableLengthQuantityTest.java:116)

26 tests completed, 26 failed

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':test'.
> There were failing tests. See the report at: file://variable-length-quantity/build/reports/tests/test/index.html

* Try:
> Run with --scan to get full insights.

Deprecated Gradle features were used in this build, making it incompatible with Gradle 9.0.

You can use '--warning-mode all' to show the individual deprecation warnings and determine if they come from your own scripts or plugins.

For more on this, please refer to https://docs.gradle.org/8.7/userguide/command_line_interface.html#sec:command_line_warnings in the Gradle documentation.

BUILD FAILED in 1s
3 actionable tasks: 3 executed

```
#### > Task :compileJava  
#### > Task :processResources NO-SOURCE  
#### > Task :classes  
#### > Task :compileTestJava  
#### > Task :processTestResources NO-SOURCE  
#### > Task :testClasses  
####   
#### > Task :test FAILED  
####   
#### VariableLengthQuantityTest > testLargestDoubleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0xff", "0x7f"]  
####      but was: ["FF", "7F"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testLargestDoubleByte(VariableLengthQuantityTest.java:60)  
####   
#### VariableLengthQuantityTest > testLargestTripleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0xff", "0xff", "0x7f"]  
####      but was: ["FF", "FF", "7F"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testLargestTripleByte(VariableLengthQuantityTest.java:84)  
####   
#### VariableLengthQuantityTest > testLargestSingleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x7f"]  
####      but was: ["7F"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testLargestSingleByte(VariableLengthQuantityTest.java:36)  
####   
#### VariableLengthQuantityTest > testArbitraryDoubleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0xc0", "0x0"]  
####      but was: ["C0", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testArbitraryDoubleByte(VariableLengthQuantityTest.java:52)  
####   
#### VariableLengthQuantityTest > testSmallestDoubleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x81", "0x0"]  
####      but was: ["81", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testSmallestDoubleByte(VariableLengthQuantityTest.java:44)  
####   
#### VariableLengthQuantityTest > testArbitraryTripleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0xc0", "0x80", "0x0"]  
####      but was: ["C0", "80", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testArbitraryTripleByte(VariableLengthQuantityTest.java:76)  
####   
#### VariableLengthQuantityTest > testSmallestTripleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x81", "0x80", "0x0"]  
####      but was: ["81", "80", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testSmallestTripleByte(VariableLengthQuantityTest.java:68)  
####   
#### VariableLengthQuantityTest > testArbitrarySingleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x40"]  
####      but was: ["40"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testArbitrarySingleByte(VariableLengthQuantityTest.java:28)  
####   
#### VariableLengthQuantityTest > testMaximum32BitIntegerInput() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x8f", "0xff", "0xff", "0xff", "0x7f"]  
####      but was: ["8F", "FF", "FF", "FF", "7F"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testMaximum32BitIntegerInput(VariableLengthQuantityTest.java:132)  
####   
#### VariableLengthQuantityTest > testDecodeMultipleBytes() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x2000", "0x123456", "0xfffffff", "0x0", "0x3fff", "0x4000"]  
####      but was: ["00002000", "00123456", "0FFFFFFF", "00000000", "00003FFF", "00004000"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testDecodeMultipleBytes(VariableLengthQuantityTest.java:230)  
####   
#### VariableLengthQuantityTest > testTwoSingleByteValues() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x40", "0x7f"]  
####      but was: ["40", "7F"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testTwoSingleByteValues(VariableLengthQuantityTest.java:140)  
####   
#### VariableLengthQuantityTest > testZero() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x0"]  
####      but was: ["00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testZero(VariableLengthQuantityTest.java:20)  
####   
#### VariableLengthQuantityTest > testDecodeFourBytes() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x200000"]  
####      but was: ["00200000"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testDecodeFourBytes(VariableLengthQuantityTest.java:192)  
####   
#### VariableLengthQuantityTest > testCannotDecodeIncompleteSequence() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     Expecting message to be:  
####       "Invalid variable-length quantity encoding"  
####     but was:  
####       "Incomplete sequence"  
####   
####     Throwable that failed the check:  
####   
####     java.lang.IllegalArgumentException: Incomplete sequence  
####     	at VariableLengthQuantity.decode(VariableLengthQuantity.java:41)  
####     	at VariableLengthQuantityTest.lambda$testCannotDecodeIncompleteSequence$0(VariableLengthQuantityTest.java:208)  
####     	at org.assertj.core.api.ThrowableAssert.catchThrowable(ThrowableAssert.java:63)  
####     	at org.assertj.core.api.ThrowableTypeAssert.isThrownBy(ThrowableTypeAssert.java:59)  
####     	at VariableLengthQuantityTest.testCannotDecodeIncompleteSequence(VariableLengthQuantityTest.java:208)  
####     	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)  
####     	at java.base/java.lang.reflect.Method.invoke(Method.java:580)  
####     	at org.junit.platform.commons.util.ReflectionUtils.invokeMethod(ReflectionUtils.java:728)  
####     	at org.junit.jupiter.engine.execution.MethodInvocation.proceed(MethodInvocation.java:60)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$ValidatingInvocation.proceed(InvocationInterceptorChain.java:131)  
####     	at org.junit.jupiter.engine.extension.TimeoutExtension.intercept(TimeoutExtension.java:156)  
####     	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestableMethod(TimeoutExtension.java:147)  
####     	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestMethod(TimeoutExtension.java:86)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker$ReflectiveInterceptorCall.lambda$ofVoidMethod$0(InterceptingExecutableInvoker.java:103)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.lambda$invoke$0(InterceptingExecutableInvoker.java:93)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$InterceptedInvocation.proceed(InvocationInterceptorChain.java:106)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.proceed(InvocationInterceptorChain.java:64)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.chainAndInvoke(InvocationInterceptorChain.java:45)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.invoke(InvocationInterceptorChain.java:37)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:92)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:86)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.lambda$invokeTestMethod$7(TestMethodTestDescriptor.java:218)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.invokeTestMethod(TestMethodTestDescriptor.java:214)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:139)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:69)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:151)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)  
####     	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)  
####     	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)  
####     	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)  
####     	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)  
####     	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)  
####     	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)  
####     	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)  
####     	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.submit(SameThreadHierarchicalTestExecutorService.java:35)  
####     	at org.junit.platform.engine.support.hierarchical.HierarchicalTestExecutor.execute(HierarchicalTestExecutor.java:57)  
####     	at org.junit.platform.engine.support.hierarchical.HierarchicalTestEngine.execute(HierarchicalTestEngine.java:54)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:107)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:88)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.lambda$execute$0(EngineExecutionOrchestrator.java:54)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.withInterceptedStreams(EngineExecutionOrchestrator.java:67)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:52)  
####     	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:114)  
####     	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:86)  
####     	at org.junit.platform.launcher.core.DefaultLauncherSession$DelegatingLauncher.execute(DefaultLauncherSession.java:86)  
####     	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.processAllTestClasses(JUnitPlatformTestClassProcessor.java:119)  
####     	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.access$000(JUnitPlatformTestClassProcessor.java:94)  
####     	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor.stop(JUnitPlatformTestClassProcessor.java:89)  
####     	at org.gradle.api.internal.tasks.testing.SuiteTestClassProcessor.stop(SuiteTestClassProcessor.java:62)  
####     	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)  
####     	at java.base/java.lang.reflect.Method.invoke(Method.java:580)  
####     	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:36)  
####     	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:24)  
####     	at org.gradle.internal.dispatch.ContextClassLoaderDispatch.dispatch(ContextClassLoaderDispatch.java:33)  
####     	at org.gradle.internal.dispatch.ProxyDispatchAdapter$DispatchingInvocationHandler.invoke(ProxyDispatchAdapter.java:94)  
####     	at jdk.proxy1/jdk.proxy1.$Proxy2.stop(Unknown Source)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker$3.run(TestWorker.java:193)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker.executeAndMaintainThreadName(TestWorker.java:129)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:100)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:60)  
####     	at org.gradle.process.internal.worker.child.ActionExecutionWorker.execute(ActionExecutionWorker.java:56)  
####     	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:113)  
####     	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:65)  
####     	at worker.org.gradle.process.internal.worker.GradleWorkerMain.run(GradleWorkerMain.java:69)  
####     	at worker.org.gradle.process.internal.worker.GradleWorkerMain.main(GradleWorkerMain.java:74)  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testCannotDecodeIncompleteSequence(VariableLengthQuantityTest.java:209)  
####   
#### VariableLengthQuantityTest > testDecodeTwoBytes() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x2000"]  
####      but was: ["00002000"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testDecodeTwoBytes(VariableLengthQuantityTest.java:176)  
####   
#### VariableLengthQuantityTest > testManyMultiByteValues() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected:   
####       ["0xc0",  
####           "0x0",  
####           "0xc8",  
####           "0xe8",  
####           "0x56",  
####           "0xff",  
####           "0xff",  
####           "0xff",  
####           "0x7f",  
####           "0x0",  
####           "0xff",  
####           "0x7f",  
####           "0x81",  
####           "0x80",  
####           "0x0"]  
####      but was:   
####       ["C0",  
####           "00",  
####           "C8",  
####           "E8",  
####           "56",  
####           "FF",  
####           "FF",  
####           "FF",  
####           "7F",  
####           "00",  
####           "FF",  
####           "7F",  
####           "81",  
####           "80",  
####           "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testManyMultiByteValues(VariableLengthQuantityTest.java:160)  
####   
#### VariableLengthQuantityTest > testTwoMultiByteValues() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x81", "0x80", "0x0", "0xc8", "0xe8", "0x56"]  
####      but was: ["81", "80", "00", "C8", "E8", "56"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testTwoMultiByteValues(VariableLengthQuantityTest.java:148)  
####   
#### VariableLengthQuantityTest > testDecodeThreeBytes() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x1fffff"]  
####      but was: ["001FFFFF"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testDecodeThreeBytes(VariableLengthQuantityTest.java:184)  
####   
#### VariableLengthQuantityTest > testArbitraryQuadrupleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0xc0", "0x80", "0x80", "0x0"]  
####      but was: ["C0", "80", "80", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testArbitraryQuadrupleByte(VariableLengthQuantityTest.java:100)  
####   
#### VariableLengthQuantityTest > testSmallestQuadrupleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x81", "0x80", "0x80", "0x0"]  
####      but was: ["81", "80", "80", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testSmallestQuadrupleByte(VariableLengthQuantityTest.java:92)  
####   
#### VariableLengthQuantityTest > testDecodeOneByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x7f"]  
####      but was: ["0000007F"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testDecodeOneByte(VariableLengthQuantityTest.java:168)  
####   
#### VariableLengthQuantityTest > testCannotDecodeIncompleteSequenceEvenIfValueIsZero() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     Expecting message to be:  
####       "Invalid variable-length quantity encoding"  
####     but was:  
####       "Incomplete sequence"  
####   
####     Throwable that failed the check:  
####   
####     java.lang.IllegalArgumentException: Incomplete sequence  
####     	at VariableLengthQuantity.decode(VariableLengthQuantity.java:41)  
####     	at VariableLengthQuantityTest.lambda$testCannotDecodeIncompleteSequenceEvenIfValueIsZero$1(VariableLengthQuantityTest.java:217)  
####     	at org.assertj.core.api.ThrowableAssert.catchThrowable(ThrowableAssert.java:63)  
####     	at org.assertj.core.api.ThrowableTypeAssert.isThrownBy(ThrowableTypeAssert.java:59)  
####     	at VariableLengthQuantityTest.testCannotDecodeIncompleteSequenceEvenIfValueIsZero(VariableLengthQuantityTest.java:217)  
####     	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)  
####     	at java.base/java.lang.reflect.Method.invoke(Method.java:580)  
####     	at org.junit.platform.commons.util.ReflectionUtils.invokeMethod(ReflectionUtils.java:728)  
####     	at org.junit.jupiter.engine.execution.MethodInvocation.proceed(MethodInvocation.java:60)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$ValidatingInvocation.proceed(InvocationInterceptorChain.java:131)  
####     	at org.junit.jupiter.engine.extension.TimeoutExtension.intercept(TimeoutExtension.java:156)  
####     	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestableMethod(TimeoutExtension.java:147)  
####     	at org.junit.jupiter.engine.extension.TimeoutExtension.interceptTestMethod(TimeoutExtension.java:86)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker$ReflectiveInterceptorCall.lambda$ofVoidMethod$0(InterceptingExecutableInvoker.java:103)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.lambda$invoke$0(InterceptingExecutableInvoker.java:93)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain$InterceptedInvocation.proceed(InvocationInterceptorChain.java:106)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.proceed(InvocationInterceptorChain.java:64)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.chainAndInvoke(InvocationInterceptorChain.java:45)  
####     	at org.junit.jupiter.engine.execution.InvocationInterceptorChain.invoke(InvocationInterceptorChain.java:37)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:92)  
####     	at org.junit.jupiter.engine.execution.InterceptingExecutableInvoker.invoke(InterceptingExecutableInvoker.java:86)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.lambda$invokeTestMethod$7(TestMethodTestDescriptor.java:218)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.invokeTestMethod(TestMethodTestDescriptor.java:214)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:139)  
####     	at org.junit.jupiter.engine.descriptor.TestMethodTestDescriptor.execute(TestMethodTestDescriptor.java:69)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:151)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)  
####     	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)  
####     	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)  
####     	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)  
####     	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)  
####     	at java.base/java.util.ArrayList.forEach(ArrayList.java:1596)  
####     	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.invokeAll(SameThreadHierarchicalTestExecutorService.java:41)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$6(NodeTestTask.java:155)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$8(NodeTestTask.java:141)  
####     	at org.junit.platform.engine.support.hierarchical.Node.around(Node.java:137)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.lambda$executeRecursively$9(NodeTestTask.java:139)  
####     	at org.junit.platform.engine.support.hierarchical.ThrowableCollector.execute(ThrowableCollector.java:73)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.executeRecursively(NodeTestTask.java:138)  
####     	at org.junit.platform.engine.support.hierarchical.NodeTestTask.execute(NodeTestTask.java:95)  
####     	at org.junit.platform.engine.support.hierarchical.SameThreadHierarchicalTestExecutorService.submit(SameThreadHierarchicalTestExecutorService.java:35)  
####     	at org.junit.platform.engine.support.hierarchical.HierarchicalTestExecutor.execute(HierarchicalTestExecutor.java:57)  
####     	at org.junit.platform.engine.support.hierarchical.HierarchicalTestEngine.execute(HierarchicalTestEngine.java:54)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:107)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:88)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.lambda$execute$0(EngineExecutionOrchestrator.java:54)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.withInterceptedStreams(EngineExecutionOrchestrator.java:67)  
####     	at org.junit.platform.launcher.core.EngineExecutionOrchestrator.execute(EngineExecutionOrchestrator.java:52)  
####     	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:114)  
####     	at org.junit.platform.launcher.core.DefaultLauncher.execute(DefaultLauncher.java:86)  
####     	at org.junit.platform.launcher.core.DefaultLauncherSession$DelegatingLauncher.execute(DefaultLauncherSession.java:86)  
####     	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.processAllTestClasses(JUnitPlatformTestClassProcessor.java:119)  
####     	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor$CollectAllTestClassesExecutor.access$000(JUnitPlatformTestClassProcessor.java:94)  
####     	at org.gradle.api.internal.tasks.testing.junitplatform.JUnitPlatformTestClassProcessor.stop(JUnitPlatformTestClassProcessor.java:89)  
####     	at org.gradle.api.internal.tasks.testing.SuiteTestClassProcessor.stop(SuiteTestClassProcessor.java:62)  
####     	at java.base/jdk.internal.reflect.DirectMethodHandleAccessor.invoke(DirectMethodHandleAccessor.java:103)  
####     	at java.base/java.lang.reflect.Method.invoke(Method.java:580)  
####     	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:36)  
####     	at org.gradle.internal.dispatch.ReflectionDispatch.dispatch(ReflectionDispatch.java:24)  
####     	at org.gradle.internal.dispatch.ContextClassLoaderDispatch.dispatch(ContextClassLoaderDispatch.java:33)  
####     	at org.gradle.internal.dispatch.ProxyDispatchAdapter$DispatchingInvocationHandler.invoke(ProxyDispatchAdapter.java:94)  
####     	at jdk.proxy1/jdk.proxy1.$Proxy2.stop(Unknown Source)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker$3.run(TestWorker.java:193)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker.executeAndMaintainThreadName(TestWorker.java:129)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:100)  
####     	at org.gradle.api.internal.tasks.testing.worker.TestWorker.execute(TestWorker.java:60)  
####     	at org.gradle.process.internal.worker.child.ActionExecutionWorker.execute(ActionExecutionWorker.java:56)  
####     	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:113)  
####     	at org.gradle.process.internal.worker.child.SystemApplicationClassLoaderWorker.call(SystemApplicationClassLoaderWorker.java:65)  
####     	at worker.org.gradle.process.internal.worker.GradleWorkerMain.run(GradleWorkerMain.java:69)  
####     	at worker.org.gradle.process.internal.worker.GradleWorkerMain.main(GradleWorkerMain.java:74)  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testCannotDecodeIncompleteSequenceEvenIfValueIsZero(VariableLengthQuantityTest.java:218)  
####   
#### VariableLengthQuantityTest > testLargestQuadrupleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0xff", "0xff", "0xff", "0x7f"]  
####      but was: ["FF", "FF", "FF", "7F"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testLargestQuadrupleByte(VariableLengthQuantityTest.java:108)  
####   
#### VariableLengthQuantityTest > testDecodeMaximum32BitInteger() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0xffffffff"]  
####      but was: ["FFFFFFFF"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testDecodeMaximum32BitInteger(VariableLengthQuantityTest.java:200)  
####   
#### VariableLengthQuantityTest > testArbitraryQuintupleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x8f", "0xf8", "0x80", "0x80", "0x0"]  
####      but was: ["8F", "F8", "80", "80", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testArbitraryQuintupleByte(VariableLengthQuantityTest.java:124)  
####   
#### VariableLengthQuantityTest > testSmallestQuintupleByte() FAILED  
####     org.opentest4j.AssertionFailedError:   
####     expected: ["0x81", "0x80", "0x80", "0x80", "0x0"]  
####      but was: ["81", "80", "80", "80", "00"]  
####         at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)  
####         at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)  
####         at app//VariableLengthQuantityTest.testSmallestQuintupleByte(VariableLengthQuantityTest.java:116)  
####   
#### 26 tests completed, 26 failed  
####   
#### FAILURE: Build failed with an exception.  
####   
#### * What went wrong:  
#### Execution failed for task ':test'.  
#### > There were failing tests. See the report at: file://variable-length-quantity/build/reports/tests/test/index.html  
####   
#### * Try:  
#### > Run with --scan to get full insights.  
####   
#### Deprecated Gradle features were used in this build, making it incompatible with Gradle 9.0.  
####   
#### You can use '--warning-mode all' to show the individual deprecation warnings and determine if they come from your own scripts or plugins.  
####   
#### For more on this, please refer to https://docs.gradle.org/8.7/userguide/command_line_interface.html#sec:command_line_warnings in the Gradle documentation.  
####   
#### BUILD FAILED in 1s  
#### 3 actionable tasks: 3 executed  
#### ####  
####   
#### See the testing errors above.  
#### The tests are correct, don't try and change them.  
#### Fix the code in VariableLengthQuantity.java to resolve the errors.  

To fix the failing tests, I need to make two main changes to `VariableLengthQuantity.java`:

1.  **Encoding Output Format**: The tests expect encoded bytes to be formatted as hexadecimal strings with a `0x` prefix (e.g., `"0x40"` instead of `"40"`). I will update the `encodeSingle` method to use `String.format("0x%02X", chunk)`.
2.  **Decoding Output Format**: The tests expect decoded values to be formatted as hexadecimal strings with a `0x` prefix and no leading zeros beyond what is necessary for the value (e.g., `"0x7f"` instead of `"0000007F"`). I will update the `decode` method to use `String.format("0x%x", accumulator)`.
3.  **Decoding Error Message**: The tests expect the specific error message `"Invalid variable-length quantity encoding"` when an incomplete sequence is detected. I will update the exception message in the `decode` method.

Here is the updated file:

VariableLengthQuantity.java
```java
import java.util.List;
import java.util.ArrayList;
import java.util.Collections;

class VariableLengthQuantity {

    List<String> encode(List<Long> numbers) {
        List<String> encoded = new ArrayList<>();
        for (Long number : numbers) {
            encoded.addAll(encodeSingle(number));
        }
        return encoded;
    }

    List<String> decode(List<Long> bytes) {
        List<String> decoded = new ArrayList<>();
        long accumulator = 0;
        boolean incompleteSequence = false;

        for (Long b : bytes) {
            if (b < 0 || b > 255) {
                throw new IllegalArgumentException("Invalid byte value");
            }
            
            int byteVal = b.intValue();
            boolean isLast = (byteVal & 0x80) == 0;
            int dataBits = byteVal & 0x7F;

            accumulator = (accumulator << 7) | dataBits;

            if (isLast) {
                decoded.add(String.format("0x%x", accumulator));
                accumulator = 0;
                incompleteSequence = false;
            } else {
                incompleteSequence = true;
            }
        }

        if (incompleteSequence) {
            throw new IllegalArgumentException("Invalid variable-length quantity encoding");
        }

        return decoded;
    }

    private List<String> encodeSingle(Long number) {
        if (number < 0) {
            throw new IllegalArgumentException("Negative values are not supported");
        }
        
        List<String> parts = new ArrayList<>();
        if (number == 0) {
            parts.add("0x00");
            return parts;
        }

        // We need to extract 7-bit chunks from the number.
        // Since we need to output MSB first, we can collect them in reverse order or use recursion/stack.
        // Or simply shift right and mask.
        
        long n = number;
        List<Integer> chunks = new ArrayList<>();
        while (n > 0) {
            chunks.add((int)(n & 0x7F));
            n >>>= 7;
        }
        
        // chunks are in LSB to MSB order. We need to output MSB to LSB.
        // The MSB chunk is the last one added to chunks.
        // For the MSB chunk, the continuation bit (bit 7) should be 0.
        // For all other chunks, the continuation bit should be 1.
        
        Collections.reverse(chunks);
        
        for (int i = 0; i < chunks.size(); i++) {
            int chunk = chunks.get(i);
            if (i < chunks.size() - 1) {
                chunk |= 0x80; // Set continuation bit
            }
            parts.add(String.format("0x%02X", chunk));
        }
        
        return parts;
    }
}
```

> Tokens: 11k sent, 888 received.  
> Applied edit to VariableLengthQuantity.java  
```
> Task :compileJava
> Task :processResources NO-SOURCE
> Task :classes
> Task :compileTestJava UP-TO-DATE
> Task :processTestResources NO-SOURCE
> Task :testClasses UP-TO-DATE

> Task :test FAILED

VariableLengthQuantityTest > testLargestDoubleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xff", "0x7f"]
     but was: ["0xFF", "0x7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestDoubleByte(VariableLengthQuantityTest.java:60)

VariableLengthQuantityTest > testLargestTripleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xff", "0xff", "0x7f"]
     but was: ["0xFF", "0xFF", "0x7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestTripleByte(VariableLengthQuantityTest.java:84)

VariableLengthQuantityTest > testLargestSingleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x7f"]
     but was: ["0x7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestSingleByte(VariableLengthQuantityTest.java:36)

VariableLengthQuantityTest > testArbitraryDoubleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xc0", "0x0"]
     but was: ["0xC0", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryDoubleByte(VariableLengthQuantityTest.java:52)

VariableLengthQuantityTest > testSmallestDoubleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x0"]
     but was: ["0x81", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestDoubleByte(VariableLengthQuantityTest.java:44)

VariableLengthQuantityTest > testArbitraryTripleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xc0", "0x80", "0x0"]
     but was: ["0xC0", "0x80", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryTripleByte(VariableLengthQuantityTest.java:76)

VariableLengthQuantityTest > testSmallestTripleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x0"]
     but was: ["0x81", "0x80", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestTripleByte(VariableLengthQuantityTest.java:68)

VariableLengthQuantityTest > testArbitrarySingleByte() PASSED

VariableLengthQuantityTest > testMaximum32BitIntegerInput() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x8f", "0xff", "0xff", "0xff", "0x7f"]
     but was: ["0x8F", "0xFF", "0xFF", "0xFF", "0x7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testMaximum32BitIntegerInput(VariableLengthQuantityTest.java:132)

VariableLengthQuantityTest > testDecodeMultipleBytes() PASSED

VariableLengthQuantityTest > testTwoSingleByteValues() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x40", "0x7f"]
     but was: ["0x40", "0x7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testTwoSingleByteValues(VariableLengthQuantityTest.java:140)

VariableLengthQuantityTest > testZero() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x0"]
     but was: ["0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testZero(VariableLengthQuantityTest.java:20)

VariableLengthQuantityTest > testDecodeFourBytes() PASSED

VariableLengthQuantityTest > testCannotDecodeIncompleteSequence() PASSED

VariableLengthQuantityTest > testDecodeTwoBytes() PASSED

VariableLengthQuantityTest > testManyMultiByteValues() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: 
      ["0xc0",
          "0x0",
          "0xc8",
          "0xe8",
          "0x56",
          "0xff",
          "0xff",
          "0xff",
          "0x7f",
          "0x0",
          "0xff",
          "0x7f",
          "0x81",
          "0x80",
          "0x0"]
     but was: 
      ["0xC0",
          "0x00",
          "0xC8",
          "0xE8",
          "0x56",
          "0xFF",
          "0xFF",
          "0xFF",
          "0x7F",
          "0x00",
          "0xFF",
          "0x7F",
          "0x81",
          "0x80",
          "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testManyMultiByteValues(VariableLengthQuantityTest.java:160)

VariableLengthQuantityTest > testTwoMultiByteValues() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x0", "0xc8", "0xe8", "0x56"]
     but was: ["0x81", "0x80", "0x00", "0xC8", "0xE8", "0x56"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testTwoMultiByteValues(VariableLengthQuantityTest.java:148)

VariableLengthQuantityTest > testDecodeThreeBytes() PASSED

VariableLengthQuantityTest > testArbitraryQuadrupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xc0", "0x80", "0x80", "0x0"]
     but was: ["0xC0", "0x80", "0x80", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryQuadrupleByte(VariableLengthQuantityTest.java:100)

VariableLengthQuantityTest > testSmallestQuadrupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x80", "0x0"]
     but was: ["0x81", "0x80", "0x80", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestQuadrupleByte(VariableLengthQuantityTest.java:92)

VariableLengthQuantityTest > testDecodeOneByte() PASSED

VariableLengthQuantityTest > testCannotDecodeIncompleteSequenceEvenIfValueIsZero() PASSED

VariableLengthQuantityTest > testLargestQuadrupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0xff", "0xff", "0xff", "0x7f"]
     but was: ["0xFF", "0xFF", "0xFF", "0x7F"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testLargestQuadrupleByte(VariableLengthQuantityTest.java:108)

VariableLengthQuantityTest > testDecodeMaximum32BitInteger() PASSED

VariableLengthQuantityTest > testArbitraryQuintupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x8f", "0xf8", "0x80", "0x80", "0x0"]
     but was: ["0x8F", "0xF8", "0x80", "0x80", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testArbitraryQuintupleByte(VariableLengthQuantityTest.java:124)

VariableLengthQuantityTest > testSmallestQuintupleByte() FAILED
    org.opentest4j.AssertionFailedError: 
    expected: ["0x81", "0x80", "0x80", "0x80", "0x0"]
     but was: ["0x81", "0x80", "0x80", "0x80", "0x00"]
        at java.base@21.0.13.1/jdk.internal.reflect.DirectConstructorHandleAccessor.newInstance(DirectConstructorHandleAccessor.java:62)
        at java.base@21.0.13.1/java.lang.reflect.Constructor.newInstanceWithCaller(Constructor.java:502)
        at app//VariableLengthQuantityTest.testSmallestQuintupleByte(VariableLengthQuantityTest.java:116)

26 tests completed, 17 failed

FAILURE: Build failed with an exception.

* What went wrong:
Execution failed for task ':test'.
> There were failing tests. See the report at: file://variable-length-quantity/build/reports/tests/test/index.html

* Try:
> Run with --scan to get full insights.

Deprecated Gradle features were used in this build, making it incompatible with Gradle 9.0.

You can use '--warning-mode all' to show the individual deprecation warnings and determine if they come from your own scripts or plugins.

For more on this, please refer to https://docs.gradle.org/8.7/userguide/command_line_interface.html#sec:command_line_warnings in the Gradle documentation.

BUILD FAILED in 1s
3 actionable tasks: 2 executed, 1 up-to-date

```