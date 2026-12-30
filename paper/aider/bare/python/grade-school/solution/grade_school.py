class School:
    def __init__(self):
        self._roster = {}
        self._added_history = []

    def add_student(self, name, grade):
        for existing_grade, students in self._roster.items():
            if name in students:
                self._added_history.append(False)
                return
        if grade not in self._roster:
            self._roster[grade] = []
        self._roster[grade].append(name)
        self._added_history.append(True)

    def roster(self):
        all_students = []
        for grade in sorted(self._roster.keys()):
            all_students.extend(sorted(self._roster[grade]))
        return all_students

    def grade(self, grade_number):
        if grade_number in self._roster:
            return sorted(self._roster[grade_number])
        return []

    def added(self):
        return self._added_history
