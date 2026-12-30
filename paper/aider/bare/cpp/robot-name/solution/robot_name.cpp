#include "robot_name.h"
#include <random>
#include <set>
#include <chrono>
#include <algorithm>
#include <stdexcept>
#include <mutex>

namespace robot_name {

namespace {
    // Global set to track all used names to ensure uniqueness
    std::set<std::string> used_names;
    
    // Mutex for thread safety
    std::mutex name_mutex;
}

Robot::Robot() : _has_name(false) {
    reset();
}

std::string Robot::name() const {
    if (!_has_name) {
        generate_name();
    }
    return _name;
}

void Robot::reset() {
    std::lock_guard<std::mutex> lock(name_mutex);
    _has_name = false;
    _name.clear();
}

void Robot::generate_name() const {
    std::lock_guard<std::mutex> lock(name_mutex);
    
    if (_has_name) {
        return;
    }

    // Seed random number generator
    static std::mt19937 gen(std::chrono::steady_clock::now().time_since_epoch().count());
    
    // Generate two uppercase letters
    std::uniform_int_distribution<> letter_dist(0, 25);
    std::uniform_int_distribution<> digit_dist(0, 9);
    
    std::string new_name;
    new_name.reserve(5);
    
    new_name += static_cast<char>('A' + letter_dist(gen));
    new_name += static_cast<char>('A' + letter_dist(gen));
    new_name += static_cast<char>('0' + digit_dist(gen));
    new_name += static_cast<char>('0' + digit_dist(gen));
    new_name += static_cast<char>('0' + digit_dist(gen));
    
    // Check for collisions
    while (used_names.find(new_name) != used_names.end()) {
        new_name.clear();
        new_name.reserve(5);
        new_name += static_cast<char>('A' + letter_dist(gen));
        new_name += static_cast<char>('A' + letter_dist(gen));
        new_name += static_cast<char>('0' + digit_dist(gen));
        new_name += static_cast<char>('0' + digit_dist(gen));
        new_name += static_cast<char>('0' + digit_dist(gen));
    }
    
    used_names.insert(new_name);
    _name = new_name;
    _has_name = true;
}

}  // namespace robot_name
