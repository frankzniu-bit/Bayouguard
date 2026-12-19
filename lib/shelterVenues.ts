/* Large Houston venues that can serve as shelters, shown when no shelter is
 * listed open or the list can't be checked. Locations only: nothing here says
 * whether a venue is open, and neither may any screen that uses it. */

export interface ShelterVenue {
  id: string;
  name: string;
  address: string;
  lat: number;
  lng: number;
}

export const SHELTER_VENUES: ShelterVenue[] = [
  { id: 'grb', name: 'George R. Brown Convention Center', address: '1001 Avenida de las Americas, Houston, TX 77010', lat: 29.752, lng: -95.3585 },
  { id: 'nrg', name: 'NRG Center', address: '1 NRG Pkwy, Houston, TX 77054', lat: 29.6847, lng: -95.4107 },
  { id: 'alief', name: 'Alief Neighborhood Center', address: '11903 Bellaire Blvd, Houston, TX 77072', lat: 29.7066, lng: -95.5773 },
  { id: 'tracy-gee', name: 'Tracy Gee Community Center', address: '3599 Westcenter Dr, Houston, TX 77042', lat: 29.7349, lng: -95.5487 },
  { id: 'campbell', name: 'M.O. Campbell Educational Center', address: '1865 Aldine Bender Rd, Houston, TX 77032', lat: 29.9363, lng: -95.3452 },
  { id: 'lakewood', name: 'Lakewood Church', address: '3700 Southwest Fwy, Houston, TX 77027', lat: 29.7309, lng: -95.4346 },
];
