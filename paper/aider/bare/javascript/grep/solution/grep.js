#!/usr/bin/env node

// The above line is a shebang. On Unix-like operating systems, or environments,
// this will allow the script to be run by node, and thus turn this JavaScript
// file into an executable. In other words, to execute this file, you may run
// the following from your terminal:
//
// ./grep.js args
//
// If you don't have a Unix-like operating system or environment, for example
// Windows without WSL, you can use the following inside a window terminal,
// such as cmd.exe:
//
// node grep.js args
//
// Read more about shebangs here: https://en.wikipedia.org/wiki/Shebang_(Unix)

const fs = require('fs');
const path = require('path');

/**
 * Reads the given file and returns lines.
 *
 * This function works regardless of POSIX (LF) or windows (CRLF) encoding.
 *
 * @param {string} file path to file
 * @returns {string[]} the lines
 */
function readLines(file) {
  const data = fs.readFileSync(path.resolve(file), { encoding: 'utf-8' });
  return data.split(/\r?\n/);
}

const VALID_OPTIONS = [
  'n', // add line numbers
  'l', // print file names where pattern is found
  'i', // ignore case
  'v', // reverse files results
  'x', // match entire line
];

const ARGS = process.argv;

//
// This is only a SKELETON file for the 'Grep' exercise. It's been provided as a
// convenience to get you started writing code faster.
//
// This file should *not* export a function. Use ARGS to determine what to grep
// and use console.log(output) to write to the standard output.

// Parse arguments
// ARGS[0] is node, ARGS[1] is script path
// Format: node grep.js [flags] pattern file1 [file2 ...]
const flags = [];
let pattern = '';
let files = [];

// Skip first two args (node and script)
const args = ARGS.slice(2);
let argIndex = 0;

// Parse flags
while (argIndex < args.length && args[argIndex].startsWith('-')) {
  const flag = args[argIndex];
  flags.push(flag);
  argIndex++;
}

// Next arg is pattern
if (argIndex < args.length) {
  pattern = args[argIndex];
  argIndex++;
}

// Remaining args are files
files = args.slice(argIndex);

// Parse flags into options
const options = {
  printLineNumbers: false,
  printFileNames: false,
  caseInsensitive: false,
  invertMatch: false,
  matchEntireLine: false,
};

for (const flag of flags) {
  if (flag === '-n') options.printLineNumbers = true;
  if (flag === '-l') options.printFileNames = true;
  if (flag === '-i') options.caseInsensitive = true;
  if (flag === '-v') options.invertMatch = true;
  if (flag === '-x') options.matchEntireLine = true;
}

// Escape special regex characters to treat pattern as a fixed string
const escapedPattern = pattern.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// Create regex based on options
let regexSource;
if (options.matchEntireLine) {
  regexSource = `^${escapedPattern}$`;
} else {
  regexSource = escapedPattern;
}

const flagsForRegex = options.caseInsensitive ? 'i' : '';
const regex = new RegExp(regexSource, flagsForRegex);

// Process files
for (const file of files) {
  let lines;
  try {
    lines = readLines(file);
  } catch (e) {
    console.error(`Could not read file: ${file}`);
    process.exit(1);
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    // Check match
    let isMatch = regex.test(line);

    if (options.invertMatch) {
      isMatch = !isMatch;
    }

    if (isMatch) {
      if (options.printFileNames) {
        console.log(file);
        break; // Only print filename once per file
      }

      let output = '';
      if (files.length > 1) {
        output += `${file}:`;
      }
      if (options.printLineNumbers) {
        output += `${i + 1}:`;
      }
      output += line;
      console.log(output);
    }
  }
}
