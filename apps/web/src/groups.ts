// Group names come from the simulation ("inside->Георги Попаянов N"); only
// their wording changes for the screen.
export function groupLabel(name: string): string {
  return name
    .replace('->', ' → ')
    .replace(/\binside\b/, 'вътре в района')
    .replace(/\bunnamed\b/g, 'улица без име')
}
