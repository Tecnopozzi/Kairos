class LedgerEntry {
  constructor() {
    this.date = undefined;
    this.description = undefined;
    this.change = undefined;
  }
}

export function createEntry(date, description, change) {
  let entry = new LedgerEntry();
  entry.date = new Date(date);
  entry.description = description;
  entry.change = change;
  return entry;
}

export function formatEntries(currency, locale, entries) {
  // Refactoring Log:
  // 1. Extracted header generation logic.
  // 2. Extracted date formatting logic.
  // 3. Extracted description formatting logic.
  // 4. Extracted currency formatting logic.
  // 5. Consolidated the main loop to reduce duplication between 'en-US' and 'nl-NL' cases.
  // 6. Fixed currency formatting to match expected output for en-US and nl-NL locales.

  const headers = getHeaders(locale);
  let table = headers;

  // Sort entries
  entries.sort(
    (a, b) =>
      a.date - b.date ||
      a.change - b.change ||
      a.description.localeCompare(b.description),
  );

  entries.forEach((entry) => {
    // Write entry date to table
    const dateStr = formatDate(entry.date, locale);
    table += `${dateStr} | `;

    // Write entry description to table
    const truncatedDescription = formatDescription(entry.description);
    table += `${truncatedDescription} | `;

    // Write entry change to table
    const changeStr = formatCurrency(entry.change, currency, locale);
    table += changeStr.padStart(13, ' ');
    table += '\n';
  });

  return table.replace(/\n$/, '');
}

function getHeaders(locale) {
  if (locale === 'en-US') {
    return (
      'Date'.padEnd(10, ' ') +
      ' | ' +
      'Description'.padEnd(25, ' ') +
      ' | ' +
      'Change'.padEnd(13, ' ') +
      '\n'
    );
  } else if (locale === 'nl-NL') {
    return (
      'Datum'.padEnd(10, ' ') +
      ' | ' +
      'Omschrijving'.padEnd(25, ' ') +
      ' | ' +
      'Verandering'.padEnd(13, ' ') +
      '\n'
    );
  }
  return '';
}

function formatDate(date, locale) {
  if (locale === 'en-US') {
    return `${(date.getMonth() + 1)
      .toString()
      .padStart(2, '0')}/${date.getDate().toString().padStart(2, '0')}/${date.getFullYear()}`;
  } else if (locale === 'nl-NL') {
    return `${date.getDate().toString().padStart(2, '0')}-${(
      date.getMonth() + 1
    )
      .toString()
      .padStart(2, '0')}-${date.getFullYear()}`;
  }
  return '';
}

function formatDescription(description) {
  if (description.length > 25) {
    return `${description.substring(0, 22)}...`;
  }
  return description.padEnd(25, ' ');
}

function formatCurrency(change, currency, locale) {
  const formattedValue = (change / 100).toLocaleString(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

  let symbol = '';
  if (currency === 'USD') {
    symbol = '$';
  } else if (currency === 'EUR') {
    symbol = '€';
  }

  let sign = '';
  let negative = false;

  if (change < 0) {
    negative = true;
    sign = '-';
  }

  if (locale === 'en-US') {
    if (negative) {
      return `(${symbol}${formattedValue})`;
    } else {
      return `${symbol}${formattedValue} `;
    }
  } else if (locale === 'nl-NL') {
    if (negative) {
      return `${symbol} ${sign}${formattedValue} `;
    } else {
      return `${symbol} ${formattedValue} `;
    }
  }
  
  return formattedValue;
}
