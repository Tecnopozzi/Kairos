//
// This is only a SKELETON file for the 'Parallel Letter Frequency' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';

export const parallelLetterFrequency = async (texts) => {
  if (isMainThread) {
    const workers = texts.map((text) => {
      return new Promise((resolve, reject) => {
        const worker = new Worker(new URL(__filename), {
          workerData: text,
        });

        worker.on('message', (count) => {
          resolve(count);
        });

        worker.on('error', reject);
        worker.on('exit', (code) => {
          if (code !== 0) {
            reject(new Error(`Worker stopped with exit code ${code}`));
          }
        });
      });
    });

    const results = await Promise.all(workers);
    const totalCounts = {};

    for (const count of results) {
      for (const [letter, freq] of Object.entries(count)) {
        if (totalCounts[letter]) {
          totalCounts[letter] += freq;
        } else {
          totalCounts[letter] = freq;
        }
      }
    }

    return totalCounts;
  } else {
    const text = workerData;
    const counts = {};
    const lowerText = text.toLowerCase();

    // Use a regex that matches Unicode letters
    // \p{L} matches any kind of letter from any language.
    // We need to use the 'u' flag for Unicode support.
    const regex = /\p{L}/gu;
    let match;
    
    while ((match = regex.exec(lowerText)) !== null) {
      const char = match[0];
      counts[char] = (counts[char] || 0) + 1;
    }

    parentPort.postMessage(counts);
  }
};
