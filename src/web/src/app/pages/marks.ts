type Suit = 'clubs' | 'diamonds' | 'hearts' | 'spades' | 'acorns' | 'roses' | 'bells' | 'shields';

const files: { suit: Suit; file: string; author: string; publicDomain?: true }[] = [
  { suit: 'clubs', file: 'SuitClubs.svg', author: 'F l a n k e r', publicDomain: true },
  { suit: 'diamonds', file: 'Ecke_Neu.svg', author: 'Jensche' },
  { suit: 'hearts', file: 'Herz_Neu.svg', author: 'Jensche' },
  { suit: 'spades', file: 'Schaufel_Neu.svg', author: 'Jensche' },
  { suit: 'acorns', file: 'Eichel_Neu.svg', author: 'Jensche' },
  { suit: 'roses', file: 'Rosen_Neu.svg', author: 'Jensche' },
  { suit: 'bells', file: 'Schellen_Neu.svg', author: 'Jensche' },
  { suit: 'shields', file: 'Schilten_Neu.svg', author: 'Jensche' },
];

/** The credits of the suit marks, with the names of the suits and the words for "public domain" in one language. */
export function markCredits(names: Record<Suit, string>, publicDomainLabel: string) {
  return files.map(({ suit, file, author, publicDomain }) => ({
    name: names[suit],
    author,
    licence: publicDomain ? publicDomainLabel : 'CC BY-SA 4.0',
    page: `https://commons.wikimedia.org/wiki/File:${file}`,
  }));
}
