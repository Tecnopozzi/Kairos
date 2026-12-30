#include "diamond.h"
#include <algorithm>
#include <cmath>
#include <sstream>

namespace diamond {

std::vector<std::string> rows(char c) {
    std::vector<std::string> lines;
    if (c < 'A') {
        return lines;
    }
    
    int n = c - 'A';
    
    // Generate top half including middle
    for (int i = 0; i <= n; ++i) {
        char current_char = 'A' + i;
        int outer_spaces = n - i;
        int inner_spaces = (i == 0) ? 0 : 2 * i - 1;
        
        std::string row(outer_spaces, ' ');
        row += current_char;
        if (inner_spaces > 0) {
            row += std::string(inner_spaces, ' ');
            row += current_char;
        }
        row += std::string(outer_spaces, ' ');
        
        lines.push_back(row);
    }
    
    // Generate bottom half (mirror of top half excluding middle)
    for (int i = n - 1; i >= 0; --i) {
        lines.push_back(lines[i]);
    }
    
    return lines;
}

}  // namespace diamond
