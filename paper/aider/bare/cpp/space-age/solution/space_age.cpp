#include "space_age.h"

namespace space_age {

namespace {
    constexpr double EARTH_YEAR_SECONDS = 31557600.0;
}

space_age::space_age(double seconds) : sec_(seconds) {}

double space_age::seconds() const {
    return sec_;
}

double space_age::on_earth() const {
    return sec_ / EARTH_YEAR_SECONDS;
}

double space_age::on_mercury() const {
    return on_earth() / 0.2408467;
}

double space_age::on_venus() const {
    return on_earth() / 0.61519726;
}

double space_age::on_mars() const {
    return on_earth() / 1.8808158;
}

double space_age::on_jupiter() const {
    return on_earth() / 11.862615;
}

double space_age::on_saturn() const {
    return on_earth() / 29.447498;
}

double space_age::on_uranus() const {
    return on_earth() / 84.016846;
}

double space_age::on_neptune() const {
    return on_earth() / 164.79132;
}

}  // namespace space_age
