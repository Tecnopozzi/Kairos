export const encode = (phrase, key) => {
  const { a, b } = key;
  if (!areCoprime(a, 26)) {
    throw new Error('a and m must be coprime.');
  }

  const cleaned = phrase.toLowerCase().replace(/[^a-z0-9]/g, '');
  let encrypted = '';

  for (const char of cleaned) {
    if (/\d/.test(char)) {
      encrypted += char;
    } else {
      const i = char.charCodeAt(0) - 'a'.charCodeAt(0);
      const x = (a * i + b) % 26;
      encrypted += String.fromCharCode(x + 'a'.charCodeAt(0));
    }
  }

  const chunks = [];
  for (let i = 0; i < encrypted.length; i += 5) {
    chunks.push(encrypted.slice(i, i + 5));
  }

  return chunks.join(' ');
};

export const decode = (phrase, key) => {
  const { a, b } = key;
  if (!areCoprime(a, 26)) {
    throw new Error('a and m must be coprime.');
  }

  const cleaned = phrase.replace(/[^a-z0-9]/g, '');
  const mmi = modInverse(a, 26);
  let decrypted = '';

  for (const char of cleaned) {
    if (/\d/.test(char)) {
      decrypted += char;
    } else {
      const y = char.charCodeAt(0) - 'a'.charCodeAt(0);
      const x = (mmi * (y - b)) % 26;
      // Ensure positive result for modulo
      const normalizedX = (x + 26) % 26;
      decrypted += String.fromCharCode(normalizedX + 'a'.charCodeAt(0));
    }
  }

  return decrypted;
};

const areCoprime = (a, m) => {
  if (a < 0) a = -a;
  if (m < 0) m = -m;
  while (m !== 0) {
    const t = m;
    m = a % m;
    a = t;
  }
  return a === 1;
};

const modInverse = (a, m) => {
  if (a < 0) a = -a;
  for (let x = 1; x < m; x++) {
    if ((a * x) % m === 1) {
      return x;
    }
  }
  throw new Error('Modular multiplicative inverse does not exist.');
};
