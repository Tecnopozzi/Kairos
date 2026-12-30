class QueenAttackCalculator {

    private final Queen queen1;
    private final Queen queen2;

    QueenAttackCalculator(Queen queen1, Queen queen2) {
        if (queen1.getRow() == queen2.getRow() && queen1.getColumn() == queen2.getColumn()) {
            throw new IllegalArgumentException("Queens must not occupy the same square.");
        }
        this.queen1 = queen1;
        this.queen2 = queen2;
    }

    boolean canQueensAttackOneAnother() {
        if (queen1.getRow() == queen2.getRow() ||
            queen1.getColumn() == queen2.getColumn()) {
            return true;
        }

        final int rowDiff = Math.abs(queen1.getRow() - queen2.getRow());
        final int colDiff = Math.abs(queen1.getColumn() - queen2.getColumn());

        return rowDiff == colDiff;
    }

}
