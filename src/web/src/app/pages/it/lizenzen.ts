import { Component } from '@angular/core';

import { markCredits } from '../marks';

/** The Italian version of pages/de/lizenzen.ts, which says what has to stay in step with the apps. */
@Component({
  selector: 'app-lizenzen',
  templateUrl: './lizenzen.html',
})
export class Lizenzen {
  protected readonly marks = markCredits(
    {
      clubs: 'Fiori',
      diamonds: 'Quadri',
      hearts: 'Cuori',
      spades: 'Picche',
      acorns: 'Ghiande',
      roses: 'Rose',
      bells: 'Campanelle',
      shields: 'Scudi',
    },
    'pubblico dominio',
  );
}
