#if !defined(QUEEN_ATTACK_H)
#define QUEEN_ATTACK_H

#include <utility>
#include <stdexcept>
#include <cmath>
#include <cstdlib>

namespace queen_attack {

    class chess_board {
    public:
        chess_board(std::pair<int, int> white, std::pair<int, int> black) 
            : white_(white), black_(black) {
            if (white.first < 0 || white.first > 7 || white.second < 0 || white.second > 7) {
                throw std::domain_error("Invalid position");
            }
            if (black.first < 0 || black.first > 7 || black.second < 0 || black.second > 7) {
                throw std::domain_error("Invalid position");
            }
            if (white == black) {
                throw std::domain_error("Queens cannot occupy the same position");
            }
        }

        std::pair<int, int> white() const { return white_; }
        std::pair<int, int> black() const { return black_; }

        bool can_attack() const {
            int row_diff = std::abs(white_.first - black_.first);
            int col_diff = std::abs(white_.second - black_.second);

            return (white_.first == black_.first) || 
                   (white_.second == black_.second) || 
                   (row_diff == col_diff);
        }

    private:
        std::pair<int, int> white_;
        std::pair<int, int> black_;
    };

}  // namespace queen_attack

#endif // QUEEN_ATTACK_H
