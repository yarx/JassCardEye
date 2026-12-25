import { NgTemplateOutlet } from '@angular/common';
import { Component } from '@angular/core';

interface Placement {
  x: number;
  y: number;
  degrees: number;
}

const cardSize = { width: 58, height: 90 };

const cards = [
  { suit: 'clubs', rank: '6' },
  { suit: 'hearts', rank: '9' },
  { suit: 'spades', rank: '7' },
  { suit: 'diamonds', rank: '8' },
];

const stackedPlacements: Placement[] = [
  { x: 75, y: 101, degrees: -6 },
  { x: 84, y: 93, degrees: 5 },
  { x: 76, y: 99, degrees: -3 },
  { x: 86, y: 94, degrees: 8 },
];

const scatteredPlacements: Placement[] = [
  { x: 46, y: 66, degrees: -12 },
  { x: 112, y: 63, degrees: 9 },
  { x: 46, y: 154, degrees: 10 },
  { x: 138, y: 150, degrees: -16 },
];

const animations = [
  {
    card: 'motion-safe:animate-guide-card-1',
    frame: 'opacity-0 motion-safe:animate-guide-frame-1',
    counter: 'motion-safe:animate-guide-counter-1',
  },
  {
    card: 'motion-safe:animate-guide-card-2',
    frame: 'opacity-0 motion-safe:animate-guide-frame-2',
    counter: 'motion-safe:animate-guide-counter-2',
  },
  {
    card: 'motion-safe:animate-guide-card-3',
    frame: 'opacity-0 motion-safe:animate-guide-frame-3',
    counter: 'motion-safe:animate-guide-counter-3',
  },
  {
    card: 'motion-safe:animate-guide-card-4',
    frame: 'opacity-100 motion-safe:animate-guide-frame-4',
    counter: 'motion-safe:animate-guide-counter-4',
  },
];

function boundsOf({ x, y, degrees }: Placement) {
  const radians = (Math.abs(degrees) * Math.PI) / 180;
  const width = cardSize.width * Math.cos(radians) + cardSize.height * Math.sin(radians);
  const height = cardSize.width * Math.sin(radians) + cardSize.height * Math.cos(radians);
  return { x: x - width / 2, y: y - height / 2, width, height };
}

function transformOf({ x, y, degrees }: Placement) {
  return `translate(${x} ${y}) rotate(${degrees})`;
}

@Component({
  selector: 'app-card-guide',
  imports: [NgTemplateOutlet],
  templateUrl: './card-guide.html',
})
export class CardGuide {
  protected readonly stacked = cards.map((card, index) => ({
    ...card,
    count: index + 1,
    transform: transformOf(stackedPlacements[index]),
    bounds: boundsOf(stackedPlacements[index]),
    animations: animations[index],
  }));

  protected readonly scattered = cards.map((card, index) => ({
    ...card,
    transform: transformOf(scatteredPlacements[index]),
  }));
}
