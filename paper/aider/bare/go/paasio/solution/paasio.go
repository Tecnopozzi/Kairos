package paasio

import "io"

// Define readCounter and writeCounter types here.

// For the return of the function NewReadWriteCounter, you must also define a type that satisfies the ReadWriteCounter interface.

type readCounter struct {
	reader io.Reader
	bytes  int64
	count  int
}

type writeCounter struct {
	writer io.Writer
	bytes  int64
	count  int
}

type readWriteCounter struct {
	readCounter
	writeCounter
}

func NewWriteCounter(writer io.Writer) WriteCounter {
	return &writeCounter{
		writer: writer,
	}
}

func NewReadCounter(reader io.Reader) ReadCounter {
	return &readCounter{
		reader: reader,
	}
}

func NewReadWriteCounter(readwriter io.ReadWriter) ReadWriteCounter {
	return &readWriteCounter{
		readCounter: readCounter{
			reader: readwriter,
		},
		writeCounter: writeCounter{
			writer: readwriter,
		},
	}
}

func (rc *readCounter) Read(p []byte) (int, error) {
	n, err := rc.reader.Read(p)
	rc.bytes += int64(n)
	rc.count++
	return n, err
}

func (rc *readCounter) ReadCount() (int64, int) {
	return rc.bytes, rc.count
}

func (wc *writeCounter) Write(p []byte) (int, error) {
	n, err := wc.writer.Write(p)
	wc.bytes += int64(n)
	wc.count++
	return n, err
}

func (wc *writeCounter) WriteCount() (int64, int) {
	return wc.bytes, wc.count
}
