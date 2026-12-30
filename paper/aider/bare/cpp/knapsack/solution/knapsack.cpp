#include "knapsack.h"
#include <vector>
#include <algorithm>

namespace knapsack
{

int maximum_value(int maximum_weight, const std::vector<Item>& items)
{
    if (maximum_weight < 0) {
        return 0;
    }

    std::vector<int> dp(maximum_weight + 1, 0);

    for (const auto& item : items) {
        for (int w = maximum_weight; w >= item.weight; --w) {
            dp[w] = std::max(dp[w], dp[w - item.weight] + item.value);
        }
    }

    return dp[maximum_weight];
}

} // namespace knapsack
