import java.util.Collection;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;

class CustomSet<T> {
    private final List<T> elements;

    CustomSet() {
        this.elements = new ArrayList<>();
    }

    CustomSet(Collection<T> data) {
        this.elements = new ArrayList<>();
        for (T item : data) {
            add(item);
        }
    }

    boolean isEmpty() {
        return elements.isEmpty();
    }

    boolean contains(T element) {
        return elements.contains(element);
    }

    boolean isDisjoint(CustomSet<T> other) {
        for (T element : elements) {
            if (other.contains(element)) {
                return false;
            }
        }
        return true;
    }

    boolean add(T element) {
        if (elements.contains(element)) {
            return false;
        }
        elements.add(element);
        return true;
    }

    @Override
    public boolean equals(Object obj) {
        if (this == obj) {
            return true;
        }
        if (obj == null || getClass() != obj.getClass()) {
            return false;
        }
        CustomSet<?> other = (CustomSet<?>) obj;
        if (elements.size() != other.elements.size()) {
            return false;
        }
        return isSubset((CustomSet<T>) other);
    }

    @Override
    public int hashCode() {
        return Objects.hash(elements);
    }

    CustomSet<T> getIntersection(CustomSet<T> other) {
        CustomSet<T> intersection = new CustomSet<>();
        for (T element : elements) {
            if (other.contains(element)) {
                intersection.elements.add(element);
            }
        }
        return intersection;
    }

    CustomSet<T> getUnion(CustomSet<T> other) {
        CustomSet<T> union = new CustomSet<>(elements);
        for (T element : other.elements) {
            union.add(element);
        }
        return union;
    }

    CustomSet<T> getDifference(CustomSet<T> other) {
        CustomSet<T> difference = new CustomSet<>();
        for (T element : elements) {
            if (!other.contains(element)) {
                difference.elements.add(element);
            }
        }
        return difference;
    }

    boolean isSubset(CustomSet<T> other) {
        for (T element : elements) {
            if (!other.contains(element)) {
                return false;
            }
        }
        return true;
    }
}
