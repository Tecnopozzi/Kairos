package robot

// See defs.go for other definitions

// Step 1
// Define N, E, S, W here.

type Dir byte

const (
	N Dir = iota
	E
	S
	W
)

var currentDir = N
var currentX, currentY int

func Right() {
	currentDir = (currentDir + 1) % 4
}

func Left() {
	currentDir = (currentDir + 3) % 4
}

func Advance() {
	switch currentDir {
	case N:
		currentY++
	case E:
		currentX++
	case S:
		currentY--
	case W:
		currentX--
	}
}

func (d Dir) String() string {
	switch d {
	case N:
		return "North"
	case E:
		return "East"
	case S:
		return "South"
	case W:
		return "West"
	}
	return ""
}

// Step 2
// Define Action type here.

type Action byte

const (
	ActTurnRight Action = 'R'
	ActTurnLeft  Action = 'L'
	ActAdvance   Action = 'A'
)

func StartRobot(command chan Command, action chan Action) {
	go func() {
		for cmd := range command {
			switch cmd {
			case CommandRight:
				action <- ActTurnRight
			case CommandLeft:
				action <- ActTurnLeft
			case CommandAdvance:
				action <- ActAdvance
			}
		}
		close(action)
	}()
}

func Room(extent Rect, robot Step2Robot, action chan Action, report chan Step2Robot) {
	go func() {
		curRobot := robot
		for act := range action {
			switch act {
			case ActTurnRight:
				curRobot.Dir = (curRobot.Dir + 1) % 4
			case ActTurnLeft:
				curRobot.Dir = (curRobot.Dir + 3) % 4
			case ActAdvance:
				nextX := curRobot.X
				nextY := curRobot.Y
				switch curRobot.Dir {
				case N:
					nextY++
				case E:
					nextX++
				case S:
					nextY--
				case W:
					nextX--
				}
				if curRobot.X >= extent.Min.X && curRobot.X < extent.Max.X &&
					curRobot.Y >= extent.Min.Y && curRobot.Y < extent.Max.Y {
					if nextX >= extent.Min.X && nextX < extent.Max.X &&
						nextY >= extent.Min.Y && nextY < extent.Max.Y {
						curRobot.X = nextX
						curRobot.Y = nextY
					}
				}
			}
		}
		report <- curRobot
	}()
}

// Step 3
// Define Action3 type here.

type Action3 struct {
	Name   string
	Action byte
}

func StartRobot3(name, script string, action chan Action3, log chan string) {
	go func() {
		for _, ch := range script {
			var act byte
			switch ch {
			case 'R':
				act = 'R'
			case 'L':
				act = 'L'
			case 'A':
				act = 'A'
			default:
				log <- "undefined command"
				return
			}
			action <- Action3{Name: name, Action: act}
		}
		close(action)
	}()
}

func Room3(extent Rect, robots []Step3Robot, action chan Action3, rep chan []Step3Robot, log chan string) {
	// Check for duplicate names and out of bounds initially
	nameMap := make(map[string]bool)
	for _, r := range robots {
		if r.Name == "" {
			log <- "no name"
			continue
		}
		if nameMap[r.Name] {
			log <- "duplicate name"
			continue
		}
		nameMap[r.Name] = true

		if r.X < extent.Min.X || r.X >= extent.Max.X || r.Y < extent.Min.Y || r.Y >= extent.Max.Y {
			log <- "out of bounds"
			continue
		}
	}

	// Check for overlapping positions
	for i := 0; i < len(robots); i++ {
		for j := i + 1; j < len(robots); j++ {
			if robots[i].X == robots[j].X && robots[i].Y == robots[j].Y {
				log <- "same position"
				return
			}
		}
	}

	// Map to track robots by name for unknown robot logging
	robotByName := make(map[string]*Step3Robot)
	for i := range robots {
		robotByName[robots[i].Name] = &robots[i]
	}

	go func() {
		for act := range action {
			robot, exists := robotByName[act.Name]
			if !exists {
				log <- "unknown robot"
				continue
			}

			switch act.Action {
			case 'R':
				robot.Dir = (robot.Dir + 1) % 4
			case 'L':
				robot.Dir = (robot.Dir + 3) % 4
			case 'A':
				nextX := robot.X
				nextY := robot.Y
				switch robot.Dir {
				case N:
					nextY++
				case E:
					nextX++
				case S:
					nextY--
				case W:
					nextX--
				}

				// Check if new position is within bounds
				if nextX < extent.Min.X || nextX >= extent.Max.X || nextY < extent.Min.Y || nextY >= extent.Max.Y {
					log <- "out of bounds"
					continue
				}

				// Check if new position overlaps with another robot
				for _, other := range robots {
					if other.Name != robot.Name && other.X == nextX && other.Y == nextY {
						log <- "collision"
						continue
					}
				}

				robot.X = nextX
				robot.Y = nextY
			}
		}
		rep <- robots
	}()
}
