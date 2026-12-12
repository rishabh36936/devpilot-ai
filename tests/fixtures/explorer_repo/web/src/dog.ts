import { Animal, sound } from './lib/animal';

export class Dog extends Animal {
  bark() {
    return sound();
  }
}
