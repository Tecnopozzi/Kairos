package linkedlist

import "errors"

// Define the List and Element types here.

type Element struct {
	value int
	next  *Element
}

type List struct {
	head *Element
	tail *Element
	size int
}

func New(elements []int) *List {
	list := &List{}
	for _, element := range elements {
		list.Push(element)
	}
	return list
}

func (l *List) Size() int {
	return l.size
}

func (l *List) Push(element int) {
	newElement := &Element{
		value: element,
		next:  nil,
	}
	if l.tail != nil {
		l.tail.next = newElement
		l.tail = newElement
	} else {
		l.head = newElement
		l.tail = newElement
	}
	l.size++
}

func (l *List) Pop() (int, error) {
	if l.head == nil {
		return 0, errors.New("list is empty")
	}
	value := l.head.value
	l.head = l.head.next
	if l.head == nil {
		l.tail = nil
	}
	l.size--
	return value, nil
}

func (l *List) Array() []int {
	result := make([]int, 0, l.size)
	current := l.head
	for current != nil {
		result = append(result, current.value)
		current = current.next
	}
	return result
}

func (l *List) Reverse() *List {
	newList := &List{}
	current := l.head
	for current != nil {
		// To reverse, we prepend each element to the new list.
		// Since our Push appends to tail, we can't just use Push here easily
		// if we want to maintain the "prepend" logic for reversal without
		// changing Push semantics.
		// However, we can just construct the new list by iterating and
		// inserting at the head manually, or by using a different approach.
		
		// Let's use a simple head-insertion for the new list to reverse order.
		newElement := &Element{
			value: current.value,
			next:  newList.head,
		}
		newList.head = newElement
		if newList.tail == nil {
			newList.tail = newElement
		}
		newList.size++
		
		current = current.next
	}
	return newList
}
