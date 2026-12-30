//
// This is only a SKELETON file for the 'Zebra Puzzle' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class ZebraPuzzle {
  constructor() {
    this.solution = this.solve();
  }

  waterDrinker() {
    return this.solution.waterDrinker;
  }

  zebraOwner() {
    return this.solution.zebraOwner;
  }

  solve() {
    const nationalities = ['Englishman', 'Spaniard', 'Ukrainian', 'Norwegian', 'Japanese'];
    const colors = ['red', 'green', 'ivory', 'yellow', 'blue'];
    const pets = ['dog', 'snail', 'fox', 'horse', 'zebra'];
    const beverages = ['coffee', 'tea', 'milk', 'orangeJuice', 'water'];
    const hobbies = ['dancing', 'painting', 'reading', 'football', 'chess'];

    // Helper to generate permutations
    const permute = (arr) => {
      if (arr.length <= 1) return [arr];
      const result = [];
      for (let i = 0; i < arr.length; i++) {
        const rest = [...arr.slice(0, i), ...arr.slice(i + 1)];
        for (const perm of permute(rest)) {
          result.push([arr[i], ...perm]);
        }
      }
      return result;
    };

    // 1. Nationalities: Norwegian is fixed at index 0.
    const natPerms = permute(['Englishman', 'Spaniard', 'Ukrainian', 'Japanese']);
    const validNatPerms = natPerms.map(p => ['Norwegian', ...p]);

    // 2. Colors: Blue is fixed at index 1.
    // Green is immediately to the right of Ivory.
    const colorOthers = ['red', 'green', 'ivory', 'yellow'];
    const colorPerms = permute(colorOthers);
    const validColorPerms = colorPerms
      .map(p => {
        // Insert 'blue' at index 1
        return [p[0], 'blue', p[1], p[2], p[3]];
      })
      .filter(p => {
        const ivoryIdx = p.indexOf('ivory');
        const greenIdx = p.indexOf('green');
        return greenIdx === ivoryIdx + 1;
      });

    // 3. Beverages: Milk is fixed at index 2.
    const bevOthers = ['coffee', 'tea', 'orangeJuice', 'water'];
    const bevPerms = permute(bevOthers);
    const validBevPerms = bevPerms.map(p => [p[0], p[1], 'milk', p[2], p[3]]);

    // 4. Hobbies: All permutations
    const hobPerms = permute(hobbies);

    // 5. Pets: All permutations
    const petPerms = permute(pets);

    // Iterate and check constraints
    for (const nats of validNatPerms) {
      for (const cols of validColorPerms) {
        // Constraint 2: Englishman lives in the red house
        if (nats.indexOf('Englishman') !== cols.indexOf('red')) continue;

        for (const bevs of validBevPerms) {
          // Constraint 4: The person in the green house drinks coffee
          if (cols.indexOf('green') !== bevs.indexOf('coffee')) continue;
          
          // Constraint 5: The Ukrainian drinks tea
          if (nats.indexOf('Ukrainian') !== bevs.indexOf('tea')) continue;

          for (const hobs of hobPerms) {
            // Constraint 8: The person in the yellow house is a painter
            if (cols.indexOf('yellow') !== hobs.indexOf('painting')) continue;

            // Constraint 14: The Japanese person plays chess
            if (nats.indexOf('Japanese') !== hobs.indexOf('chess')) continue;

            for (const pets of petPerms) {
              // Constraint 3: The Spaniard owns the dog
              if (nats.indexOf('Spaniard') !== pets.indexOf('dog')) continue;

              // Constraint 7: The snail owner likes to go dancing
              if (pets.indexOf('snail') !== hobs.indexOf('dancing')) continue;

              // Constraint 12: The painter's house is next to the house with the horse
              const painterIdx = hobs.indexOf('painting');
              const horseIdx = pets.indexOf('horse');
              if (Math.abs(painterIdx - horseIdx) !== 1) continue;

              // Constraint 11: The person who enjoys reading lives in the house next to the person with the fox
              const readingIdx = hobs.indexOf('reading');
              const foxIdx = pets.indexOf('fox');
              if (Math.abs(readingIdx - foxIdx) !== 1) continue;

              // Constraint 13: The person who plays football drinks orange juice
              const footballIdx = hobs.indexOf('football');
              const ojIdx = bevs.indexOf('orangeJuice');
              if (footballIdx !== ojIdx) continue;

              // If we got here, we have a valid solution
              const waterIdx = bevs.indexOf('water');
              const zebraIdx = pets.indexOf('zebra');
              
              return {
                waterDrinker: nats[waterIdx],
                zebraOwner: nats[zebraIdx]
              };
            }
          }
        }
      }
    }
    
    throw new Error('No solution found');
  }
}
