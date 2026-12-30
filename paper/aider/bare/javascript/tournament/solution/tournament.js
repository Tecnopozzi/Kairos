//
// This is only a SKELETON file for the 'Tournament' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const tournamentTally = (results) => {
  const teams = {};

  const processMatch = (team1, team2, result) => {
    if (!teams[team1]) {
      teams[team1] = { mp: 0, w: 0, d: 0, l: 0, p: 0 };
    }
    if (!teams[team2]) {
      teams[team2] = { mp: 0, w: 0, d: 0, l: 0, p: 0 };
    }

    teams[team1].mp += 1;
    teams[team2].mp += 1;

    if (result === 'win') {
      teams[team1].w += 1;
      teams[team1].p += 3;
      teams[team2].l += 1;
    } else if (result === 'loss') {
      teams[team1].l += 1;
      teams[team2].w += 1;
      teams[team2].p += 3;
    } else if (result === 'draw') {
      teams[team1].d += 1;
      teams[team1].p += 1;
      teams[team2].d += 1;
      teams[team2].p += 1;
    }
  };

  const lines = results.split('\n');
  for (const line of lines) {
    const trimmedLine = line.trim();
    if (!trimmedLine) continue;

    const parts = trimmedLine.split(';');
    if (parts.length !== 3) continue;

    const [team1, team2, result] = parts;
    if (['win', 'loss', 'draw'].includes(result)) {
      processMatch(team1, team2, result);
    }
  }

  const teamList = Object.keys(teams).map((name) => {
    const stats = teams[name];
    return {
      name,
      mp: stats.mp,
      w: stats.w,
      d: stats.d,
      l: stats.l,
      p: stats.p,
    };
  });

  teamList.sort((a, b) => {
    if (b.p !== a.p) {
      return b.p - a.p;
    }
    return a.name.localeCompare(b.name);
  });

  const header = 'Team'.padEnd(31) + '| MP |  W |  D |  L |  P';
  const rows = [header];

  for (const team of teamList) {
    const row =
      team.name.padEnd(31) +
      `| ${team.mp.toString().padStart(2)} | ${team.w.toString().padStart(2)} | ${team.d.toString().padStart(2)} | ${team.l.toString().padStart(2)} | ${team.p.toString().padStart(2)}`;
    rows.push(row);
  }

  return rows.join('\n');
};
