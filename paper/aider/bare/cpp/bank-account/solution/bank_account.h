#if !defined(BANK_ACCOUNT_H)
#define BANK_ACCOUNT_H

#include <mutex>
#include <stdexcept>
#include <memory>

namespace Bankaccount {
class Bankaccount {
public:
    Bankaccount() : mtx_(std::make_unique<std::mutex>()) {}
    ~Bankaccount() = default;

    // Allow move constructor and assignment because mutex is wrapped in unique_ptr
    Bankaccount(Bankaccount&&) = default;
    Bankaccount& operator=(Bankaccount&&) = default;

    // Delete copy constructor and assignment operator
    Bankaccount(const Bankaccount&) = delete;
    Bankaccount& operator=(const Bankaccount&) = delete;

    void open();
    void close();
    void deposit(int amount);
    void withdraw(int amount);
    int balance() const;

private:
    std::unique_ptr<std::mutex> mtx_;
    int balance_ = 0;
    bool is_open_ = false;
};

}  // namespace Bankaccount

#endif  // BANK_ACCOUNT_H
