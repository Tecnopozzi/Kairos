package sublist

// Relation type is defined in relations.go file.

func Sublist(l1, l2 []int) Relation {
	switch {
	case len(l1) == len(l2):
		if isSublist(l1, l2) {
			return RelationEqual
		}
		return RelationUnequal
	case len(l1) < len(l2):
		if isSublist(l1, l2) {
			return RelationSublist
		}
		return RelationUnequal
	default:
		if isSublist(l2, l1) {
			return RelationSuperlist
		}
		return RelationUnequal
	}
}

func isSublist(shorter, longer []int) bool {
	if len(shorter) == 0 {
		return true
	}
	if len(shorter) > len(longer) {
		return false
	}

	for i := 0; i <= len(longer)-len(shorter); i++ {
		match := true
		for j := 0; j < len(shorter); j++ {
			if longer[i+j] != shorter[j] {
				match = false
				break
			}
		}
		if match {
			return true
		}
	}
	return false
}
