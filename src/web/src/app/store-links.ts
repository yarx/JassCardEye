import { Component } from '@angular/core';

@Component({
  selector: 'app-store-links',
  templateUrl: './store-links.html',
})
export class StoreLinks {
  protected readonly appStore = 'https://apps.apple.com/app/jasscardeye/id6810358416';
  protected readonly googlePlay = 'https://play.google.com/store/apps/details?id=ch.yarx.jasscardeye';
}
