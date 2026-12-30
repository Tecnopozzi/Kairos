#if !defined(CLOCK_H)
#define CLOCK_H

#include <string>
#include <iosfwd>
#include <cstdint>

namespace date_independent {

class Clock {
public:
    Clock(int hours, int minutes);
    
    int hours() const;
    int minutes() const;
    
    Clock plus(int minutes) const;
    
    bool operator==(const Clock& other) const;
    bool operator!=(const Clock& other) const;
    
    std::string to_string() const;

private:
    int total_minutes_; // Stored as minutes from 00:00, normalized to [0, 1440)
    
    Clock(int total_minutes);
};

std::ostream& operator<<(std::ostream& os, const Clock& clock);

}  // namespace date_independent

#endif // CLOCK_H
