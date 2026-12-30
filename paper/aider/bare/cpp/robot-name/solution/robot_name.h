#if !defined(ROBOT_NAME_H)
#define ROBOT_NAME_H

#include <string>

namespace robot_name {

class Robot {
public:
    Robot();
    ~Robot() = default;
    
    std::string name() const;
    void reset();

private:
    mutable std::string _name;
    bool _has_name;
    
    void generate_name() const;
};

// Alias to satisfy tests expecting lowercase 'robot'
using robot = Robot;

}  // namespace robot_name

#endif // ROBOT_NAME_H
