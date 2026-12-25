import { Component } from '@angular/core';

import { markCredits } from '../marks';

/** The French version of pages/de/lizenzen.ts, which says what has to stay in step with the apps. */
@Component({
  selector: 'app-lizenzen',
  templateUrl: './lizenzen.html',
})
export class Lizenzen {
  protected readonly marks = markCredits(
    {
      clubs: 'Trèfle',
      diamonds: 'Carreau',
      hearts: 'Cœur',
      spades: 'Pique',
      acorns: 'Glands',
      roses: 'Roses',
      bells: 'Grelots',
      shields: 'Écussons',
    },
    'domaine public',
  );
}
