#include "sublist.h"
#include <algorithm>

namespace sublist {

namespace {
    bool is_sublist(const std::vector<int>& sub, const std::vector<int>& super) {
        if (sub.empty()) {
            return true;
        }
        if (sub.size() > super.size()) {
            return false;
        }
        
        for (size_t i = 0; i <= super.size() - sub.size(); ++i) {
            if (std::equal(sub.begin(), sub.end(), super.begin() + i)) {
                return true;
            }
        }
        return false;
    }
}

List_comparison sublist(const std::vector<int>& list1, const std::vector<int>& list2) {
    bool list1_is_sublist = is_sublist(list1, list2);
    bool list2_is_sublist = is_sublist(list2, list1);

    if (list1_is_sublist && list2_is_sublist) {
        return List_comparison::equal;
    } else if (list1_is_sublist) {
        return List_comparison::sublist;
    } else if (list2_is_sublist) {
        return List_comparison::superlist;
    } else {
        return List_comparison::unequal;
    }
}

}  // namespace sublist
