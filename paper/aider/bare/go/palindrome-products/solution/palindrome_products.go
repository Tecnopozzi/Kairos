package palindrome

import (
	"errors"
)

// Product holds the palindrome value and its factor pairs.
type Product struct {
	Palindrome      int
	Factorizations  [][2]int
}

// Products finds the smallest and largest palindrome products within the given range [fmin, fmax].
// It returns the smallest and largest Product structs, and an error if fmin > fmax.
func Products(fmin, fmax int) (Product, Product, error) {
	if fmin > fmax {
		return Product{}, Product{}, errors.New("fmin > fmax")
	}

	smallest := findSmallestPalindrome(fmin, fmax)
	largest := findLargestPalindrome(fmin, fmax)

	return smallest, largest, nil
}

// findSmallestPalindrome iterates through possible products to find the smallest palindrome.
func findSmallestPalindrome(fmin, fmax int) Product {
	var smallestPal Product
	smallestPal.Palindrome = fmax * fmax + 1
	smallestPal.Factorizations = nil

	for i := fmin; i <= fmax; i++ {
		for j := i; j <= fmax; j++ {
			product := i * j

			// Optimization: if current product is already larger than found smallest,
			// we can stop inner loop because products will only increase as j increases.
			if product > smallestPal.Palindrome {
				break
			}

			if isPalindrome(product) {
				if product < smallestPal.Palindrome {
					smallestPal.Palindrome = product
					smallestPal.Factorizations = [][2]int{{i, j}}
				} else if product == smallestPal.Palindrome {
					smallestPal.Factorizations = append(smallestPal.Factorizations, [2]int{i, j})
				}
			}
		}
	}

	// If no palindrome was found, return a zero-value Product or handle appropriately.
	// Based on typical exercise constraints, we assume at least one palindrome exists.
	// If not, Palindrome will be > fmax*fmax which is invalid for the range.
	if smallestPal.Palindrome > fmax*fmax {
		return Product{}, Product{}, errors.New("no palindrome found")
	}

	return smallestPal
}

// findLargestPalindrome iterates through possible products to find the largest palindrome.
func findLargestPalindrome(fmin, fmax int) Product {
	var largestPal Product
	largestPal.Palindrome = -1
	largestPal.Factorizations = nil

	for i := fmin; i <= fmax; i++ {
		for j := i; j <= fmax; j++ {
			product := i * j

			// Optimization: if current product is smaller than found largest,
			// we can stop inner loop because products will only increase as j increases.
			if product < largestPal.Palindrome {
				break
			}

			if isPalindrome(product) {
				if product > largestPal.Palindrome {
					largestPal.Palindrome = product
					largestPal.Factorizations = [][2]int{{i, j}}
				} else if product == largestPal.Palindrome {
					largestPal.Factorizations = append(largestPal.Factorizations, [2]int{i, j})
				}
			}
		}
	}

	if largestPal.Palindrome == -1 {
		return Product{}, Product{}, errors.New("no palindrome found")
	}

	return largestPal
}

// isPalindrome checks if a number is a palindrome.
func isPalindrome(n int) bool {
	if n < 0 {
		return false
	}
	if n == 0 {
		return true
	}

	var reversed int
	temp := n
	for temp > 0 {
		reversed = reversed*10 + temp%10
		temp /= 10
	}

	return n == reversed
}
