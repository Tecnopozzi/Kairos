#include "spiral_matrix.h"

namespace spiral_matrix {

std::vector<std::vector<int>> spiral_matrix(int size) {
    std::vector<std::vector<int>> matrix(size, std::vector<int>(size, 0));
    
    if (size == 0) {
        return matrix;
    }
    
    int top = 0;
    int bottom = size - 1;
    int left = 0;
    int right = size - 1;
    int current = 1;
    
    while (top <= bottom && left <= right) {
        // Traverse right
        for (int i = left; i <= right; ++i) {
            matrix[top][i] = current++;
        }
        top++;
        
        // Traverse down
        for (int i = top; i <= bottom; ++i) {
            matrix[i][right] = current++;
        }
        right--;
        
        // Traverse left
        if (top <= bottom) {
            for (int i = right; i >= left; --i) {
                matrix[bottom][i] = current++;
            }
            bottom--;
        }
        
        // Traverse up
        if (left <= right) {
            for (int i = bottom; i >= top; --i) {
                matrix[i][left] = current++;
            }
            left++;
        }
    }
    
    return matrix;
}

}  // namespace spiral_matrix
