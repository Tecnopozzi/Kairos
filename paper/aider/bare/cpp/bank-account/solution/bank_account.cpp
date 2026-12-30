#include "bank_account.h"

namespace Bankaccount {

void Bankaccount::open() {
    std::lock_guard<std::mutex> lock(*mtx_);
    if (is_open_) {
        throw std::runtime_error("Account already open");
    }
    is_open_ = true;
    balance_ = 0;
}

void Bankaccount::close() {
    std::lock_guard<std::mutex> lock(*mtx_);
    if (!is_open_) {
        throw std::runtime_error("Account is not open");
    }
    is_open_ = false;
}

void Bankaccount::deposit(int amount) {
    std::lock_guard<std::mutex> lock(*mtx_);
    if (!is_open_) {
        throw std::runtime_error("Account is not open");
    }
    if (amount < 0) {
        throw std::runtime_error("Amount to deposit must be positive");
    }
    balance_ += amount;
}

void Bankaccount::withdraw(int amount) {
    std::lock_guard<std::mutex> lock(*mtx_);
    if (!is_open_) {
        throw std::runtime_error("Account is not open");
    }
    if (amount < 0) {
        throw std::runtime_error("Amount to withdraw must be positive");
    }
    if (balance_ < amount) {
        throw std::runtime_error("Insufficient funds");
    }
    balance_ -= amount;
}

int Bankaccount::balance() const {
    std::lock_guard<std::mutex> lock(*mtx_);
    if (!is_open_) {
        throw std::runtime_error("Account is not open");
    }
    return balance_;
}

}  // namespace Bankaccount
