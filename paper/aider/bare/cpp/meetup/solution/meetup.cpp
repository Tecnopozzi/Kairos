#include "meetup.h"
#include <iostream>
#include <iomanip>
#include <sstream>
#include <ctime>

namespace meetup {

    namespace {
        int get_days_in_month(int year, int month) {
            std::tm tm = {};
            tm.tm_year = year - 1900;
            tm.tm_mon = month; // Next month
            tm.tm_mday = 0;    // 0th day of next month is last day of current month
            tm.tm_hour = 0;
            tm.tm_min = 0;
            tm.tm_sec = 0;
            tm.tm_isdst = -1;
            mktime(&tm);
            return tm.tm_mday;
        }
        
        int get_weekday_of_month(int year, int month, int day) {
            std::tm tm = {};
            tm.tm_year = year - 1900;
            tm.tm_mon = month - 1;
            tm.tm_mday = day;
            tm.tm_hour = 0;
            tm.tm_min = 0;
            tm.tm_sec = 0;
            tm.tm_isdst = -1;
            mktime(&tm);
            return tm.tm_wday;
        }
    }

    scheduler::scheduler(boost::gregorian::date date) : date_(date) {}

    std::string scheduler::calculate(int year, int month, int week_num, int weekday) const {
        int days_in_month = get_days_in_month(year, month);
        
        // Find the first day of the month
        std::tm first_day_tm = {};
        first_day_tm.tm_year = year - 1900;
        first_day_tm.tm_mon = month - 1;
        first_day_tm.tm_mday = 1;
        first_day_tm.tm_hour = 0;
        first_day_tm.tm_min = 0;
        first_day_tm.tm_sec = 0;
        first_day_tm.tm_isdst = -1;
        mktime(&first_day_tm);
        
        int first_day_wday = first_day_tm.tm_wday; // 0=Sun, 1=Mon, ...
        
        // Calculate the day of the month for the first occurrence of the target weekday
        // (target_wday - first_day_wday + 7) % 7 gives days to add to 1st to get first occurrence
        int days_offset = (weekday - first_day_wday + 7) % 7;
        int first_occurrence_day = 1 + days_offset;
        
        int target_day = 0;
        
        if (week_num == 1) {
            target_day = first_occurrence_day;
        } else if (week_num == 2) {
            target_day = first_occurrence_day + 7;
        } else if (week_num == 3) {
            target_day = first_occurrence_day + 14;
        } else if (week_num == 4) {
            target_day = first_occurrence_day + 21;
        } else if (week_num == 5) { // Last
            // Find the last occurrence
            // Start from first occurrence and add 7s until we exceed days_in_month
            int d = first_occurrence_day;
            while (d + 7 <= days_in_month) {
                d += 7;
            }
            target_day = d;
        } else if (week_num == 6) { // Teenth
            // Teenth days are 13-19. Find the one that matches the weekday.
            for (int d = 13; d <= 19; ++d) {
                if (get_weekday_of_month(year, month, d) == weekday) {
                    target_day = d;
                    break;
                }
            }
        }
        
        return format_date(year, month, target_day);
    }

    std::string scheduler::format_date(int year, int month, int day) const {
        std::ostringstream oss;
        oss << std::setfill('0') << std::setw(4) << year << "-"
            << std::setfill('0') << std::setw(2) << month << "-"
            << std::setfill('0') << std::setw(2) << day;
        return oss.str();
    }

    std::string scheduler::monteenth() const {
        return calculate(date_.year(), date_.month(), 6, 1);
    }
    std::string scheduler::tuesteenth() const {
        return calculate(date_.year(), date_.month(), 6, 2);
    }
    std::string scheduler::wednesteenth() const {
        return calculate(date_.year(), date_.month(), 6, 3);
    }
    std::string scheduler::thursteenth() const {
        return calculate(date_.year(), date_.month(), 6, 4);
    }
    std::string scheduler::friteenth() const {
        return calculate(date_.year(), date_.month(), 6, 5);
    }
    std::string scheduler::saturteenth() const {
        return calculate(date_.year(), date_.month(), 6, 6);
    }
    std::string scheduler::sunteenth() const {
        return calculate(date_.year(), date_.month(), 6, 0);
    }

    std::string scheduler::first_monday() const {
        return calculate(date_.year(), date_.month(), 1, 1);
    }
    std::string scheduler::first_tuesday() const {
        return calculate(date_.year(), date_.month(), 1, 2);
    }
    std::string scheduler::first_wednesday() const {
        return calculate(date_.year(), date_.month(), 1, 3);
    }
    std::string scheduler::first_thursday() const {
        return calculate(date_.year(), date_.month(), 1, 4);
    }
    std::string scheduler::first_friday() const {
        return calculate(date_.year(), date_.month(), 1, 5);
    }
    std::string scheduler::first_saturday() const {
        return calculate(date_.year(), date_.month(), 1, 6);
    }
    std::string scheduler::first_sunday() const {
        return calculate(date_.year(), date_.month(), 1, 0);
    }

    std::string scheduler::second_monday() const {
        return calculate(date_.year(), date_.month(), 2, 1);
    }
    std::string scheduler::second_tuesday() const {
        return calculate(date_.year(), date_.month(), 2, 2);
    }
    std::string scheduler::second_wednesday() const {
        return calculate(date_.year(), date_.month(), 2, 3);
    }
    std::string scheduler::second_thursday() const {
        return calculate(date_.year(), date_.month(), 2, 4);
    }
    std::string scheduler::second_friday() const {
        return calculate(date_.year(), date_.month(), 2, 5);
    }
    std::string scheduler::second_saturday() const {
        return calculate(date_.year(), date_.month(), 2, 6);
    }
    std::string scheduler::second_sunday() const {
        return calculate(date_.year(), date_.month(), 2, 0);
    }

    std::string scheduler::third_monday() const {
        return calculate(date_.year(), date_.month(), 3, 1);
    }
    std::string scheduler::third_tuesday() const {
        return calculate(date_.year(), date_.month(), 3, 2);
    }
    std::string scheduler::third_wednesday() const {
        return calculate(date_.year(), date_.month(), 3, 3);
    }
    std::string scheduler::third_thursday() const {
        return calculate(date_.year(), date_.month(), 3, 4);
    }
    std::string scheduler::third_friday() const {
        return calculate(date_.year(), date_.month(), 3, 5);
    }
    std::string scheduler::third_saturday() const {
        return calculate(date_.year(), date_.month(), 3, 6);
    }
    std::string scheduler::third_sunday() const {
        return calculate(date_.year(), date_.month(), 3, 0);
    }

    std::string scheduler::fourth_monday() const {
        return calculate(date_.year(), date_.month(), 4, 1);
    }
    std::string scheduler::fourth_tuesday() const {
        return calculate(date_.year(), date_.month(), 4, 2);
    }
    std::string scheduler::fourth_wednesday() const {
        return calculate(date_.year(), date_.month(), 4, 3);
    }
    std::string scheduler::fourth_thursday() const {
        return calculate(date_.year(), date_.month(), 4, 4);
    }
    std::string scheduler::fourth_friday() const {
        return calculate(date_.year(), date_.month(), 4, 5);
    }
    std::string scheduler::fourth_saturday() const {
        return calculate(date_.year(), date_.month(), 4, 6);
    }
    std::string scheduler::fourth_sunday() const {
        return calculate(date_.year(), date_.month(), 4, 0);
    }

    std::string scheduler::last_monday() const {
        return calculate(date_.year(), date_.month(), 5, 1);
    }
    std::string scheduler::last_tuesday() const {
        return calculate(date_.year(), date_.month(), 5, 2);
    }
    std::string scheduler::last_wednesday() const {
        return calculate(date_.year(), date_.month(), 5, 3);
    }
    std::string scheduler::last_thursday() const {
        return calculate(date_.year(), date_.month(), 5, 4);
    }
    std::string scheduler::last_friday() const {
        return calculate(date_.year(), date_.month(), 5, 5);
    }
    std::string scheduler::last_saturday() const {
        return calculate(date_.year(), date_.month(), 5, 6);
    }
    std::string scheduler::last_sunday() const {
        return calculate(date_.year(), date_.month(), 5, 0);
    }

}  // namespace meetup
