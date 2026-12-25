import { Component } from '@angular/core';

import { markCredits } from '../marks';

/**
 * The facts of the Über page in both apps - its texts in l10n/, its links in AboutView.swift and
 * AboutScreen.kt - for reading on the web, but not a copy of it: the library lines here are more complete,
 * and the website adds its own. A licence or credit that changes in the apps has to change here too, in every
 * language, and the other way round. The files and authors of the suit marks are in pages/marks.ts, once for
 * all languages.
 */
@Component({
  selector: 'app-lizenzen',
  templateUrl: './lizenzen.html',
})
export class Lizenzen {
  protected readonly marks = markCredits(
    {
      clubs: 'Kreuz',
      diamonds: 'Ecken',
      hearts: 'Herz',
      spades: 'Schaufel',
      acorns: 'Eichel',
      roses: 'Rosen',
      bells: 'Schellen',
      shields: 'Schilten',
    },
    'gemeinfrei',
  );
}
