import { Component } from '@angular/core';

import { markCredits } from '../marks';

/** The English version of pages/de/lizenzen.ts, which says what has to stay in step with the apps. */
@Component({
  selector: 'app-lizenzen',
  templateUrl: './lizenzen.html',
})
export class Lizenzen {
  protected readonly marks = markCredits(
    {
      clubs: 'Clubs',
      diamonds: 'Diamonds',
      hearts: 'Hearts',
      spades: 'Spades',
      acorns: 'Acorns',
      roses: 'Roses',
      bells: 'Bells',
      shields: 'Shields',
    },
    'public domain',
  );
}
