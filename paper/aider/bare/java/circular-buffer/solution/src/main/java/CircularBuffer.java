class CircularBuffer<T> {

    private final T[] buffer;
    private final int size;
    private int readIndex;
    private int count;

    CircularBuffer(final int size) {
        this.size = size;
        @SuppressWarnings("unchecked")
        T[] tempBuffer = (T[]) new Object[size];
        this.buffer = tempBuffer;
        this.readIndex = 0;
        this.count = 0;
    }

    T read() throws BufferIOException {
        if (count == 0) {
            throw new BufferIOException("Buffer is empty");
        }
        T data = buffer[readIndex];
        readIndex = (readIndex + 1) % size;
        count--;
        return data;
    }

    void write(T data) throws BufferIOException {
        if (count == size) {
            throw new BufferIOException("Buffer is full");
        }
        int writeIndex = (readIndex + count) % size;
        buffer[writeIndex] = data;
        count++;
    }

    void overwrite(T data) {
        if (count < size) {
            try {
                write(data);
            } catch (BufferIOException e) {
                // This should not happen because we checked count < size
                throw new RuntimeException(e);
            }
        } else {
            buffer[readIndex] = data;
            readIndex = (readIndex + 1) % size;
        }
    }

    void clear() {
        readIndex = 0;
        count = 0;
    }
}
