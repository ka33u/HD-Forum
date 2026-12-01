'use strict';

// PostgreSQL's built-in English parser does not split unspaced Han text.
// Keep a portable inverted index in DB Search's own tables using Han bigrams.
// ASCII terms, category filters, result ranking and read checks stay with NodeBB.
function tokenize(text, indexing) {
  return text.replace(/\p{Script=Han}+/gu, run => {
    const chars = Array.from(run, char => char.codePointAt(0).toString(16));
    const terms = [];
    for (let i = 0; i < chars.length; i++) {
      if (indexing || chars.length === 1) terms.push('tpz' + chars[i]);
      if (i + 1 < chars.length) terms.push('tpz' + chars[i] + 'x' + chars[i + 1]);
    }
    return ' ' + terms.join(' ') + ' ';
  });
}

exports.index = async function (payload) {
  for (const entry of payload.data) {
    if (typeof entry.content === 'string') entry.content = tokenize(entry.content, true);
  }
  return payload;
};

exports.query = async function (payload) {
  if (typeof payload.content === 'string') payload.content = tokenize(payload.content, false);
  return payload;
};

exports.topic = async function (payload) {
  if (typeof payload.term === 'string') payload.term = tokenize(payload.term, false);
  return payload;
};
