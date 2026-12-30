#if !defined(MEETUP_H)
#define MEETUP_H

#include <string>
#include <boost/date_time/gregorian/gregorian.hpp>

namespace meetup {

    class scheduler {
    public:
        scheduler(boost::gregorian::date date);
        
        std::string monteenth() const;
        std::string tuesteenth() const;
        std::string wednesteenth() const;
        std::string thursteenth() const;
        std::string friteenth() const;
        std::string saturteenth() const;
        std::string sunteenth() const;
        
        std::string first_monday() const;
        std::string first_tuesday() const;
        std::string first_wednesday() const;
        std::string first_thursday() const;
        std::string first_friday() const;
        std::string first_saturday() const;
        std::string first_sunday() const;
        
        std::string second_monday() const;
        std::string second_tuesday() const;
        std::string second_wednesday() const;
        std::string second_thursday() const;
        std::string second_friday() const;
        std::string second_saturday() const;
        std::string second_sunday() const;
        
        std::string third_monday() const;
        std::string third_tuesday() const;
        std::string third_wednesday() const;
        std::string third_thursday() const;
        std::string third_friday() const;
        std::string third_saturday() const;
        std::string third_sunday() const;
        
        std::string fourth_monday() const;
        std::string fourth_tuesday() const;
        std::string fourth_wednesday() const;
        std::string fourth_thursday() const;
        std::string fourth_friday() const;
        std::string fourth_saturday() const;
        std::string fourth_sunday() const;
        
        std::string last_monday() const;
        std::string last_tuesday() const;
        std::string last_wednesday() const;
        std::string last_thursday() const;
        std::string last_friday() const;
        std::string last_saturday() const;
        std::string last_sunday() const;

    private:
        boost::gregorian::date date_;
        std::string calculate(int year, int month, int week_num, int weekday) const;
        std::string format_date(int year, int month, int day) const;
    };

}  // namespace meetup

#endif // MEETUP_H
