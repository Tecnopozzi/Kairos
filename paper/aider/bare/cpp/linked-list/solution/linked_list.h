#pragma once

#include <stdexcept>
#include <cstddef>

namespace linked_list {

template <typename T>
class List {
public:
    struct Node {
        T value;
        Node* prev;
        Node* next;
        
        Node(const T& val) : value(val), prev(nullptr), next(nullptr) {}
    };

    List() : head_(nullptr), tail_(nullptr), count_(0) {}
    
    ~List() {
        while (head_) {
            Node* next = head_->next;
            delete head_;
            head_ = next;
        }
    }

    void push(const T& value) {
        Node* new_node = new Node(value);
        if (!tail_) {
            head_ = tail_ = new_node;
        } else {
            tail_->next = new_node;
            new_node->prev = tail_;
            tail_ = new_node;
        }
        count_++;
    }

    T pop() {
        if (!tail_) {
            throw std::runtime_error("Cannot pop from an empty list");
        }
        Node* node_to_remove = tail_;
        T value = node_to_remove->value;
        
        if (head_ == tail_) {
            head_ = nullptr;
            tail_ = nullptr;
        } else {
            tail_ = tail_->prev;
            tail_->next = nullptr;
            node_to_remove->prev = nullptr;
        }
        
        delete node_to_remove;
        count_--;
        return value;
    }

    T shift() {
        if (!head_) {
            throw std::runtime_error("Cannot shift from an empty list");
        }
        Node* node_to_remove = head_;
        T value = node_to_remove->value;
        
        if (head_ == tail_) {
            head_ = nullptr;
            tail_ = nullptr;
        } else {
            head_ = head_->next;
            head_->prev = nullptr;
            node_to_remove->next = nullptr;
        }
        
        delete node_to_remove;
        count_--;
        return value;
    }

    void unshift(const T& value) {
        Node* new_node = new Node(value);
        if (!head_) {
            head_ = tail_ = new_node;
        } else {
            head_->prev = new_node;
            new_node->next = head_;
            head_ = new_node;
        }
        count_++;
    }

    std::size_t count() const {
        return count_;
    }

    bool erase(const T& value) {
        Node* current = head_;
        while (current) {
            if (current->value == value) {
                if (current->prev) {
                    current->prev->next = current->next;
                } else {
                    head_ = current->next;
                }
                
                if (current->next) {
                    current->next->prev = current->prev;
                } else {
                    tail_ = current->prev;
                }
                
                delete current;
                count_--;
                return true;
            }
            current = current->next;
        }
        return false;
    }

private:
    Node* head_;
    Node* tail_;
    std::size_t count_;
};

}  // namespace linked_list
