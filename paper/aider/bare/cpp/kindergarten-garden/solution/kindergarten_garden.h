#pragma once

#include <string>
#include <array>
#include <vector>

namespace kindergarten_garden {

    enum class Plants {
        grass,
        clover,
        radishes,
        violets,
        unknown
    };

    std::array<Plants, 4> plants(std::string row1, std::string row2, std::string student);

}  // namespace kindergarten_garden
