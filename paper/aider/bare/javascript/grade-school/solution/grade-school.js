//
// This is only a SKELETON file for the 'Grade School' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class GradeSchool {
  constructor() {
    this._roster = {};
  }

  roster() {
    const sortedGrades = Object.keys(this._roster)
      .map(Number)
      .sort((a, b) => a - b);

    const result = {};
    for (const grade of sortedGrades) {
      // Return a copy of the sorted student list for this grade
      result[grade] = [...this._roster[grade]].sort();
    }
    return result;
  }

  add(name, grade) {
    // Check if student already exists in any grade
    for (const existingGrade in this._roster) {
      if (this._roster[existingGrade].includes(name)) {
        // Remove from existing grade
        this._roster[existingGrade] = this._roster[existingGrade].filter(
          (student) => student !== name
        );
      }
    }

    // Add to new grade
    if (!this._roster[grade]) {
      this._roster[grade] = [];
    }
    this._roster[grade].push(name);
  }

  grade(grade) {
    if (!this._roster[grade]) {
      return [];
    }
    // Return a copy of the sorted student list for this grade
    return [...this._roster[grade]].sort();
  }
}
