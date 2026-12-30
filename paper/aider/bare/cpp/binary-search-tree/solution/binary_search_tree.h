#if !defined(BINARY_SEARCH_TREE_H)
#define BINARY_SEARCH_TREE_H

#include <memory>
#include <string>
#include <vector>
#include <iostream>
#include <stack>
#include <iterator>

namespace binary_search_tree {

template <typename T>
class binary_tree {
public:
    binary_tree(T data) : data_(std::move(data)), left_(nullptr), right_(nullptr) {}

    void insert(T const& value) {
        if (value <= data_) {
            if (left_) {
                left_->insert(value);
            } else {
                left_ = std::make_unique<binary_tree<T>>(binary_tree<T>(value));
            }
        } else {
            if (right_) {
                right_->insert(value);
            } else {
                right_ = std::make_unique<binary_tree<T>>(binary_tree<T>(value));
            }
        }
    }

    T const& data() const { return data_; }
    
    std::unique_ptr<binary_tree<T>> left() const {
        return left_;
    }
    
    std::unique_ptr<binary_tree<T>> right() const {
        return right_;
    }

    std::unique_ptr<binary_tree<T>> left_;
    std::unique_ptr<binary_tree<T>> right_;

    // Iterator for inorder traversal
    class iterator {
    public:
        using iterator_category = std::input_iterator_tag;
        using value_type = T;
        using difference_type = std::ptrdiff_t;
        using pointer = T const*;
        using reference = T const&;

        iterator() : stack_(), current_(nullptr) {}
        
        iterator(binary_tree<T>* root) : stack_(), current_(root) {
            push_left(current_);
        }

        reference operator*() const {
            return current_->data_;
        }

        pointer operator->() const {
            return &(current_->data_);
        }

        iterator& operator++() {
            if (!current_) {
                return *this;
            }
            
            if (current_->right_) {
                current_ = current_->right_.get();
                push_left(current_);
            } else {
                binary_tree<T>* parent;
                while (!stack_.empty() && stack_.top()->right_.get() == current_) {
                    current_ = stack_.top();
                    stack_.pop();
                }
                if (stack_.empty()) {
                    current_ = nullptr;
                } else {
                    current_ = stack_.top();
                    stack_.pop();
                }
            }
            return *this;
        }

        bool operator==(iterator const& other) const {
            return current_ == other.current_;
        }

        bool operator!=(iterator const& other) const {
            return current_ != other.current_;
        }

    private:
        std::stack<binary_tree<T>*> stack_;
        binary_tree<T>* current_;

        void push_left(binary_tree<T>* node) {
            while (node) {
                stack_.push(node);
                node = node->left_.get();
            }
        }
    };

    iterator begin() const {
        return iterator(this);
    }

    iterator end() const {
        return iterator();
    }

private:
    T data_;
};

} // namespace binary_search_tree

#endif // BINARY_SEARCH_TREE_H
