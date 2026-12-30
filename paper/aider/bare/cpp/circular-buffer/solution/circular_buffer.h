#if !defined(CIRCULAR_BUFFER_H)
#define CIRCULAR_BUFFER_H

#include <stdexcept>
#include <vector>

namespace circular_buffer {

template <typename ValueType>
class circular_buffer {
public:
    explicit circular_buffer(std::size_t capacity)
        : buffer_(capacity), m_head(0), m_size(0), m_capacity(capacity) {
    }

    void write(ValueType value) {
        if (m_size == m_capacity) {
            throw std::overflow_error("Buffer is full");
        }
        
        std::size_t index = (m_head + m_size) % m_capacity;
        buffer_[index] = value;
        m_size++;
    }

    void overwrite(ValueType value) {
        if (m_size < m_capacity) {
            write(value);
        } else {
            buffer_[m_head] = value;
            m_head = (m_head + 1) % m_capacity;
        }
    }

    ValueType read() {
        if (m_size == 0) {
            throw std::domain_error("Buffer is empty");
        }
        
        ValueType value = buffer_[m_head];
        m_head = (m_head + 1) % m_capacity;
        m_size--;
        return value;
    }

    std::size_t size() const {
        return m_size;
    }

    bool empty() const {
        return m_size == 0;
    }

    bool full() const {
        return m_size == m_capacity;
    }

    void clear() {
        m_head = 0;
        m_size = 0;
    }

private:
    std::vector<ValueType> buffer_;
    std::size_t m_head;
    std::size_t m_size;
    std::size_t m_capacity;
};

}  // namespace circular_buffer

#endif // CIRCULAR_BUFFER_H
