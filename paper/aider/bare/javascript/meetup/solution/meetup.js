//
// This is only a SKELETON file for the 'Meetup' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const meetup = (year, month, week, weekday) => {
  const daysInMonth = new Date(year, month, 0).getDate();
  const dayOfWeekMap = {
    sunday: 0,
    monday: 1,
    tuesday: 2,
    wednesday: 3,
    thursday: 4,
    friday: 5,
    saturday: 6,
  };
  const targetDayOfWeek = dayOfWeekMap[weekday.toLowerCase()];

  let candidates = [];

  for (let day = 1; day <= daysInMonth; day++) {
    const date = new Date(year, month - 1, day);
    if (date.getDay() === targetDayOfWeek) {
      candidates.push(day);
    }
  }

  let targetDay;

  if (week === 'first') {
    targetDay = candidates[0];
  } else if (week === 'second') {
    targetDay = candidates[1];
  } else if (week === 'third') {
    targetDay = candidates[2];
  } else if (week === 'fourth') {
    targetDay = candidates[3];
  } else if (week === 'last') {
    targetDay = candidates[candidates.length - 1];
  } else if (week === 'teenth') {
    targetDay = candidates.find(day => day >= 13 && day <= 19);
  }

  return new Date(year, month - 1, targetDay);
};
