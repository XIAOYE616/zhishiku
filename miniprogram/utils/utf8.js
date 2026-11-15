// Keep incomplete UTF-8 sequences between network chunks. No browser TextDecoder required.
class Utf8Decoder {
  constructor() { this.pending = []; }
  decode(buffer, final = false) {
    const bytes = this.pending.concat(Array.from(new Uint8Array(buffer || new ArrayBuffer(0))));
    this.pending = [];
    let result = '', i = 0;
    while (i < bytes.length) {
      const b = bytes[i];
      const n = b < 0x80 ? 1 : b >= 0xc2 && b <= 0xdf ? 2 : b >= 0xe0 && b <= 0xef ? 3 : b >= 0xf0 && b <= 0xf4 ? 4 : 0;
      if (!n) { result += '\ufffd'; i++; continue; }
      if (i + n > bytes.length) {
        if (!final) { this.pending = bytes.slice(i); break; }
        result += '\ufffd'; i++; continue;
      }
      let valid = true;
      for (let j = 1; j < n; j++) if ((bytes[i + j] & 0xc0) !== 0x80) valid = false;
      if (n === 3 && ((b === 0xe0 && bytes[i + 1] < 0xa0) || (b === 0xed && bytes[i + 1] >= 0xa0))) valid = false;
      if (n === 4 && ((b === 0xf0 && bytes[i + 1] < 0x90) || (b === 0xf4 && bytes[i + 1] >= 0x90))) valid = false;
      if (!valid) { result += '\ufffd'; i++; continue; }
      let code = n === 1 ? b : b & (0x7f >> n);
      for (let j = 1; j < n; j++) code = (code << 6) | (bytes[i + j] & 0x3f);
      result += String.fromCodePoint(code);
      i += n;
    }
    return result;
  }
}
module.exports = { Utf8Decoder };
