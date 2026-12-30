package erratum

import "fmt"

func Use(opener ResourceOpener, input string) (err error) {
	var resource Resource
	var ok bool

	// Keep trying to open the resource if it's a TransientError
	for {
		resource, err = opener()
		if err == nil {
			break
		}
		_, ok = err.(TransientError)
		if !ok {
			return err
		}
	}

	// Ensure the resource is closed exactly once, no matter what
	defer func() {
		resource.Close()
	}()

	// Use defer/recover to handle panics from Frob
	defer func() {
		if e := recover(); e != nil {
			if f, ok := e.(FrobError); ok {
				resource.Defrob(f.defrobTag)
				err = f
			} else {
				// If it's not a FrobError, we still need to return an error.
				// The panic value might be an error itself.
				if err, ok := e.(error); ok {
					err = err
				} else {
					err = fmt.Errorf("panic: %v", e)
				}
			}
		}
	}()

	// Call Frob on the resource
	resource.Frob(input)

	return nil
}
