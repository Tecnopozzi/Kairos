import java.util.List;
import java.util.ArrayList;
import java.util.Arrays;

class KindergartenGarden {
    private final String[] rows;
    private static final List<String> STUDENTS = Arrays.asList(
        "Alice", "Bob", "Charlie", "David",
        "Eve", "Fred", "Ginny", "Harriet",
        "Ileana", "Joseph", "Kincaid", "Larry"
    );

    KindergartenGarden(String garden) {
        this.rows = garden.split("\n");
    }

    List<Plant> getPlantsOfStudent(String student) {
        int index = STUDENTS.indexOf(student);
        if (index == -1) {
            return new ArrayList<>();
        }
        
        int startColumn = index * 2;
        char c1 = rows[0].charAt(startColumn);
        char c2 = rows[0].charAt(startColumn + 1);
        char c3 = rows[1].charAt(startColumn);
        char c4 = rows[1].charAt(startColumn + 1);
        
        List<Plant> plants = new ArrayList<>();
        plants.add(charToPlant(c1));
        plants.add(charToPlant(c2));
        plants.add(charToPlant(c3));
        plants.add(charToPlant(c4));
        
        return plants;
    }

    private Plant charToPlant(char c) {
        switch (c) {
            case 'G': return Plant.GRASS;
            case 'C': return Plant.CLOVER;
            case 'R': return Plant.RADISHES;
            case 'V': return Plant.VIOLETS;
            default: throw new IllegalArgumentException("Invalid plant character: " + c);
        }
    }
}
