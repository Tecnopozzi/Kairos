#include "clock.h"
#include <sstream>
#include <iomanip>

namespace date_independent {

namespace {
    int normalize_minutes(int minutes) {
        // Normalize minutes to be within [0, 1440)
        // 1440 minutes in a day
        int total = minutes % 1440;
        if (total < 0) {
            total += 1440;
        }
        return total;
    }
}

Clock::Clock(int hours, int minutes) 
    : total_minutes_(normalize_minutes(hours * 60 + minutes)) {
}

Clock::Clock(int total_minutes) 
    : total_minutes_(normalize_minutes(total_minutes)) {
}

int Clock::hours() const {
    return total_minutes_ / 60;
}

int Clock::minutes() const {
    return total_minutes_ % 60;
}

Clock Clock::plus(int minutes) const {
    return Clock(0, total_minutes_ + minutes);
}

bool Clock::operator==(const Clock& other) const {
    return total_minutes_ == other.total_minutes_;
}

bool Clock::operator!=(const Clock& other) const {
    return !(this->operator==(other));
}

std::string Clock::to_string() const {
    std::ostringstream oss;
    oss << std::setw(2) << std::setfill('0') << hours() << ":"
        << std::setw(2) << std::setfill('0') << minutes();
    return oss.str();
}

std::ostream& operator<<(std::ostream& os, const Clock& clock) {
    os << clock.to_string();
    return os;
}

}  // namespace date_independent
