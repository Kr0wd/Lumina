/**
 * LUMINA // Intelligent LED Visualizer & Music Station
 * Real-Time Telemetry Client & Canvas Audio Visualizer
 */

/* Custom Effects catalog: keys match engine/fx_audio.py, fx_motion.py and fx_ambient.py. */
const CUSTOM_FX = {
  audio: [
    ["au_bass_shockwave", "Bass Shockwave", "Each kick launches a pressure ring from the centre; rings expand and decay"],
    ["au_kick_fountain", "Kick Fountain", "Ballistic droplets launched from LED 0 on beats, falling back under gravity"],
    ["au_ripple_tank", "Ripple Tank", "Damped 1-D wave equation, struck at random points by spectral flux"],
    ["au_formant_bands", "Formant Bands", "Three formant resonances (low, mid, high) as Gaussian bands sliding with centroid"],
    ["au_harmonic_ladder", "Harmonic Ladder", "Overtone rungs k*f0 on a log axis, fading with harmonic number"],
    ["au_spectral_mirror", "Spectral Mirror", "Low at the centre, high at both ends; symmetric smooth spectrum envelope"],
    ["au_onset_sparks", "Onset Sparks", "Spectral flux onsets ignite sparks that cool exponentially"],
    ["au_vu_meter", "Vu Meter", "Ballistic VU fill from LED 0 with a falling peak-hold marker"],
    ["au_center_vu", "Center Vu", "Symmetric VU from the centre outward"],
    ["au_beat_comets", "Beat Comets", "Beats launch comets alternately from each end; tails decay as power laws"],
    ["au_doppler_wave", "Doppler Wave", "Travelling wave whose wavelength compresses with spectral centroid"],
    ["au_resonant_strings", "Resonant Strings", "Standing-wave modes of a string; mode number follows centroid, amplitude energy"],
    ["au_soft_flash", "Soft Flash", "Beat flash spread across the whole gradient, decaying; capped at 3 per second"],
    ["au_vocal_glow", "Vocal Glow", "Voice presence opens a glow from the centre"],
    ["au_bass_breath", "Bass Breath", "Whole gradient breathes with the bass envelope"],
    ["au_treble_glitter", "Treble Glitter", "Twinkle density follows the treble band"],
    ["au_pressure_wave", "Pressure Wave", "Acoustic density injected at LED 0 propagates down the strip"],
    ["au_ripple_pool", "Ripple Pool", "Beats drop stones at random points; each makes two fronts moving apart"],
    ["au_spectrum_scroll", "Spectrum Scroll", "Spectrogram ribbon: centroid picks the colour, energy the brightness, scrolling"],
    ["au_tempo_pendulum", "Tempo Pendulum", "A pendulum bob swinging once per beat period"],
    ["au_energy_tide", "Energy Tide", "Fill level is a mass on a spring driven by energy; it overshoots and settles"],
    ["au_overtone_shimmer", "Overtone Shimmer", "Harmonic series k=1..6 as standing waves summed, each phase rotating at k times f"],
    ["au_crest_lightning", "Crest Lightning", "High crest factor (peaky audio) strikes jagged noise bolts"],
    ["au_gravity_well", "Gravity Well", "Particles attracted to the centre, blasted outward by bass hits"],
    ["au_band_split", "Band Split", "Bass drives the left third, mids the centre, treble the right; seams blend"],
    ["au_chladni_nodes", "Chladni Nodes", "Standing-wave modes set by the centroid; sand gathers on the dark nodes"],
    ["au_kuramoto_lock", "Kuramoto Lock", "148 coupled oscillators that snap into phase on kicks and drift apart on vocals"],
    ["au_seismic_waves", "Seismic Waves", "Kicks are quakes: fast P front, slower S front, dispersive Rayleigh coda"],
    ["au_ferrofluid_spikes", "Ferrofluid Spikes", "Bass field past the Rosensweig threshold raises sharp ferrofluid spikes"],
    ["au_mach_cone", "Mach Cone", "A sound source breaking Mach 1 on loud passages; Doppler-shifted wavefronts"],
    ["au_axon_spikes", "Axon Spikes", "FitzHugh-Nagumo nerve pulses fired by kicks and onsets; they annihilate head-on"],
    ["au_faraday_ripples", "Faraday Ripples", "Bass shakes the tank; the mode at half the drive frequency grows into ripples"],
    ["au_fput_recurrence", "FPUT Recurrence", "Kicks load a nonlinear chain's lowest mode; energy climbs the modes and returns"],
    ["au_sonoluminescence", "Sonoluminescence", "Kicks inflate cavitation bubbles that implode into hot flashes"],
    ["au_langmuir_packets", "Langmuir Packets", "Plasma wave packets: carriers outrun their envelopes, short waves damp out"],
    ["au_stochastic_resonance", "Midnight Fireflies", "Scattered sparks wink on and off, gathering in time with the bass"],
    ["au_feigenbaum_cascade", "Fractal Pulse", "Calm color splits into restless flickering patterns as the music builds"],
    ["au_quantum_zeno", "Strobe Freeze", "A glowing orb sways across the strip and freezes in place on every hit"],
    ["au_bragg_diffraction", "Prism Cathedral", "Bright bands of light fan out and sharpen as the singer holds a note"],
    ["au_casimir_vacuum", "Velvet Compression", "Two bright walls squeeze a soft glow between them, pushed apart by the music"],
    ["au_bz_clock", "Neon Heartbeat", "Waves of neon spread from every beat like the ripples of a living pulse"],
    ["au_lorentz_cyclotron", "Solar Orbit", "Glowing sparks loop and drift along the strip, curling tighter with the bass"],
    ["au_piezo_fracture", "Crystal Shatter", "Pressure builds under the bass until cracks of light race across the strip"],
    ["au_acoustic_levitation", "Floating Pearls", "Pearls of light hover in a row, held up by the music and sinking when it fades"],
    ["au_hopf_cycles", "Harmonic Bloom", "Color blooms out of the dark and swirls faster as the music swells"],
    ["au_mathieu_tongues", "Tempo Lock", "Only the part of the strip in step with the tempo wakes up and sways"],
    ["au_anderson_localization", "Lantern Burst", "Each beat lights a lantern that stays put when it is quiet and spills out when it is loud"],
    ["au_vacuum_rabi", "Twin Mirage", "A bright center flutters slowly while its mirrored edges shimmer faster"],
    ["au_fermi_sea", "Ember Tide", "A glowing tide rises with the bass, and sparks leap out of it on the beat"],
    ["au_kondo_cloud", "Aura Halo", "A rippling halo around a bright core, drawing tighter as the bass deepens"],
    ["au_josephson_slips", "Arc Flash", "Sparks crackle along the strip once the music is loud enough to set them off"],
    ["au_landau_zener", "Horizon Leap", "Pairs of light lines glide together on each beat and leap past each other"],
    ["au_synchrotron_beaming", "Laser Sweep", "Bright beams race around the strip and narrow into lasers as it gets louder"],
    ["au_meissner_expulsion", "Magnetic Shield", "A dark shield holds back the glow until a loud surge breaks through"],
    ["au_stark_splitting", "Vocal Aurora", "Thin lines of color split and fan apart as the voice rises"],
    ["au_sitar_resonance", "Sitar Resonance", "Twelve shimmering strings ring out whenever the melody touches their note"],
    ["au_bollywood_spotlight", "Bollywood Spotlight", "Warm spotlights sweep the stage and glide onto the singer when the voice soars"],
    ["au_firework_finale", "Firework Finale", "Every beat sends up a shell that bursts into a shower of twinkling sparks"],
    ["au_velvet_wave", "Velvet Wave", "A deep full-strip swell woven from the bass, the voice and the shimmer on top"],
    ["au_golden_lotus", "Golden Lotus", "A lotus of light opens from the centre as the melody swells and pulses on the beat"],
    ["au_dhol_thunder", "Dhol Thunder", "Every kick rolls waves in from both ends that crash together in a bright bloom"],
    ["au_raga_ribbon", "Raga Ribbon", "The melody leaves a glowing ribbon that traces every rise, fall and ornament"],
    ["au_string_section", "String Section", "Long bow strokes sweep the strip, leaving a warm trail that trembles with vibrato"],
    ["au_bass_canyon", "Bass Canyon", "The bass carves a dark canyon with glowing walls while treble dust glitters"],
    ["au_confetti_drop", "Confetti Drop", "Confetti gathers through the build, then the drop blasts it across the strip"],
  ],
  motion: [
    ["mo_perlin_drift", "Perlin Drift", "Two-octave Perlin field drifting along the strip"],
    ["mo_shear_layers", "Shear Layers", "Two noise layers sliding past each other; light where they overlap"],
    ["mo_sine_traverse", "Sine Traverse", "A raised-cosine band travelling end to end, carrying the gradient with it"],
    ["mo_solitons", "Solitons", "KdV solitons: sech^2 pulses whose speed is proportional to their height"],
    ["mo_particle_fountain", "Particle Fountain", "A continuous fountain from the centre: droplets arc out and fall back"],
    ["mo_comet_train", "Comet Train", "Evenly spaced comets on a loop, each with a power-law tail"],
    ["mo_bouncing_balls", "Bouncing Balls", "Balls under gravity bouncing off LED 0 with restitution 0.9, relaunched when spent"],
    ["mo_breaking_wave", "Breaking Wave", "Sawtooth wave train that steepens toward its crest, like surf"],
    ["mo_vortex_street", "Vortex Street", "Karman vortex street: blobs shed alternately and advected downstream"],
    ["mo_lava_convection", "Lava Convection", "Hot blobs rising and cooling: buoyant plumes on a slow noise field"],
    ["mo_dual_conveyor", "Dual Conveyor", "Two belts running in opposite directions, interleaved by noise"],
    ["mo_spring_chain", "Spring Chain", "Mass-spring chain with random impulses: waves travel and reflect off the ends"],
    ["mo_gradient_scroll", "Gradient Scroll", "The full palette gradient, scrolling"],
    ["mo_scanner", "Scanner", "Eased ping-pong scanner with a fading wake"],
    ["mo_interference", "Interference", "Two counter-propagating waves of slightly different wavelength beat against each other"],
    ["mo_rain_streaks", "Rain Streaks", "Droplets falling toward LED 0 at terminal velocity, with short streaks"],
    ["mo_firefly_swarm", "Firefly Swarm", "Fireflies wander on noise paths and blink on their own slow cycles"],
    ["mo_tidal_flow", "Tidal Flow", "The gradient sloshes back and forth like a tide"],
    ["mo_kelvin_helmholtz", "Kelvin Helmholtz", "Shear-layer roll-up: a noise field displaced by a travelling sinusoid"],
    ["mo_ribbon_twist", "Ribbon Twist", "A twisted ribbon: brightness is the visible face, cos of a rotating helix"],
    ["mo_meteor_stream", "Meteor Stream", "Meteors of random speed with long glowing wakes that slowly cool"],
    ["mo_pulse_train", "Pulse Train", "Evenly timed pulses emitted from LED 0, each a little further along the gradient"],
    ["mo_diffusion_bloom", "Diffusion Bloom", "Heat spots dropped at random diffuse outward (explicit heat equation)"],
    ["mo_orbital_beads", "Orbital Beads", "Beads orbiting the strip loop at Kepler-like speeds (inner fast, outer slow)"],
    ["mo_chromatic_wavefront", "Chromatic Wavefront", "Palette carried by a drift plus a travelling compression wave (wavefronts bunch colour)"],
    ["mo_kdv_overtake", "KdV Overtake", "Exact two-soliton collision: the fast one passes through and jumps ahead"],
    ["mo_cherenkov_wake", "Cherenkov Wake", "A particle outrunning light in a varying medium leaves a glowing shock wake"],
    ["mo_alfven_waves", "Alfven Waves", "Waves on a magnetic field line, slowed and bent by drifting plasma clumps"],
    ["mo_marangoni_film", "Marangoni Film", "Surfactant drops spread over a thin film in thin-film interference colours"],
    ["mo_quantum_tunnel", "Quantum Tunnel", "A Schrodinger wave packet splits at a barrier; colour is the quantum phase"],
    ["mo_burgers_shocks", "Burgers Shocks", "Swells steepen into shock fronts that run, collide and merge"],
    ["mo_elastic_cradle", "Elastic Cradle", "Beads of different mass trading momentum in perfectly elastic collisions"],
    ["mo_traffic_jams", "Traffic Jams", "Cars drive forward while stop-and-go jams travel backwards"],
    ["mo_dam_break", "Dam Break", "Shallow-water bores and hydraulic jumps sloshing between two walls"],
    ["mo_sine_gordon_kinks", "Sine-Gordon Kinks", "Relativistic 2-pi twists that pass through, repel, or pulse as breathers"],
    ["mo_pilot_wave", "Silk Currents", "Two soft waves meet and weave, with bright beads riding their brightest folds"],
    ["mo_toda_lattice", "Domino Echo", "Pulses knock down the strip like dominoes and echo back from the far end"],
    ["mo_vortex_lattice", "Drifting Constellations", "Rings of light with dark hearts drift along, stalling and slipping free"],
    ["mo_chaplygin_gas", "Liquid Silk", "Smooth swells glide both ways and pass through each other untouched"],
    ["mo_vlasov_filaments", "Plasma Ribbons", "A smooth glow gathers into bright ribbons that roll and drift"],
    ["mo_ekman_spiral", "Ocean Undercurrent", "Colors twist slowly from one end to the other as streaks glide past"],
    ["mo_rayleigh_plateau", "Dewdrop String", "A thread of light ripples, then breaks into a string of glowing drops"],
    ["mo_fokker_planck", "Golden Hour Cascade", "Soft pools of light spill from hollow to hollow, then drift back"],
    ["mo_rossby_waves", "Countercurrent Tide", "Ripples run one way while their glow slowly travels the other"],
    ["mo_skyrmion_transport", "Magnetic Rings", "Rainbow-edged rings appear at one end, pulse gently and glide away"],
    ["mo_effusion_jets", "Starlight Mist", "Specks of light stream in from both ends and pass through each other"],
    ["mo_rayleigh_taylor", "Lava Plumes", "Bright fingers sink and dark bubbles rise until the whole strip turns over"],
    ["mo_directed_percolation", "Wildfire Trail", "Flickers of fire spread, branch and die out, then catch again"],
    ["mo_frenkel_kontorova", "Pearl Chain", "Knots of light slide along a glowing chain faster than the chain itself"],
    ["mo_ginzburg_landau", "Phase Twists", "Colors swirl and twist along the strip, with dark pinches where they tear"],
    ["mo_pulsatile_poiseuille", "Arterial Pulse", "A glowing flow swells and eases like a heartbeat, painting tight stripes"],
    ["mo_dirac_carriers", "Ghost Pass", "Some sparks slip straight through glowing walls while others bounce back"],
    ["mo_magnus_spin", "Curveball Glow", "Balls of light fly down the strip and swell as they curve toward you"],
    ["mo_turing_drift", "Coral Ripples", "Spots of color grow into stripes that drift, split and merge"],
    ["mo_hall_edge", "Borderline Glow", "Sparks skip along the edge while soft circles glow in place"],
    ["mo_prism_waterfall", "Prism Waterfall", "Veils of colour pour down at different speeds and gather into a soft mist"],
    ["mo_silk_lanterns", "Silk Lanterns", "Warm paper lanterns drift up the strip, swaying and flickering in the night air"],
    ["mo_paper_boats", "Paper Boats", "Little boats bob on a gentle swell as the water slowly carries them along"],
    ["mo_murmuration", "Starling Murmuration", "A flock of light wheels, stretches and splits around an unseen hawk"],
    ["mo_ink_in_water", "Ink in Water", "Drops of ink bloom and stretch into fine threads on slow swirling currents"],
    ["mo_dragon_dance", "Dragon Dance", "A long dragon of light weaves back and forth, chasing a glowing pearl"],
    ["mo_wind_grass", "Wind Through Grass", "Gusts sweep a meadow of light, every blade bending and springing back"],
    ["mo_dandelion_seeds", "Dandelion Seeds", "Puffs of glowing seeds lift off and wander along on a gusty breeze"],
    ["mo_champagne", "Champagne Bubbles", "Streams of bubbles rise, grow and speed up, then pop with a sparkle at the top"],
    ["mo_kite_festival", "Kite Festival", "Bright kites swoop on their strings as gusts roll through, tails trailing behind"],
  ],
  ambient: [
    ["am_circadian_embers", "Circadian Embers", "Embers glowing at the warm end of the palette, flaring on 40 s cycles"],
    ["am_aurora_veil", "Aurora Veil", "Slow curtains: noise folds drifting at under a LED per second"],
    ["am_deep_sea", "Deep Sea", "Abyssal gradient with slow pressure swells moving upward"],
    ["am_tungsten_glow", "Tungsten Glow", "A filament glow: steady gradient with a barely-there thermal shimmer"],
    ["am_candlelight", "Candlelight", "Three soft flames at fixed spots with gentle multi-octave flicker"],
    ["am_moonlit_tide", "Moonlit Tide", "Long shallow waves washing in, moonlight catching their crests"],
    ["am_slow_breath", "Slow Breath", "The whole gradient breathing at six breaths a minute"],
    ["am_nebula_haze", "Nebula Haze", "Gas clouds: three noise octaves, the colour drifting through the palette"],
    ["am_dawn_horizon", "Dawn Horizon", "A horizon brightening and fading on a two-minute cycle, light rising from one end"],
    ["am_fog_bank", "Fog Bank", "Low-contrast rolling fog over the gradient"],
    ["am_starfield", "Starfield", "Dim sky with stars fading in and out over seconds"],
    ["am_lagoon_caustics", "Lagoon Caustics", "Caustic light: two slow waves whose product focuses into bright seams"],
    ["am_hearth_coals", "Hearth Coals", "A bed of coals: slowly pulsing heat cells that never flicker fast"],
    ["am_forest_canopy", "Forest Canopy", "Dappled light through leaves swaying in a light breeze"],
    ["am_glacier_drift", "Glacier Drift", "Ice gradient creeping a LED every few seconds"],
    ["am_twilight_fade", "Twilight Fade", "The palette slides from one end to the other over a long dusk and back"],
    ["am_cloud_shadows", "Cloud Shadows", "Cloud shadows sliding over a lit gradient"],
    ["am_lantern_row", "Lantern Row", "Pools of light at fixed lanterns, each breathing on its own period"],
    ["am_rain_window", "Rain Window", "Slow drips sliding down glass, leaving faint trails"],
    ["am_silk_gradient", "Silk Gradient", "The palette laid end to end, drifting almost imperceptibly"],
    ["am_bioluminescence", "Bioluminescence", "Dark water with organisms glowing up slowly and fading"],
    ["am_desert_heat", "Desert Heat", "Heat haze: the gradient shimmering with a slow refractive wobble"],
    ["am_temple_incense", "Temple Incense", "Smoke wisps rising and dispersing"],
    ["am_ocean_floor", "Ocean Floor", "Light filtering down to the sea floor: deep base with swaying light shafts"],
    ["am_still_pool", "Still Pool", "A still pool: the gradient with a ring spreading every so often"],
    ["am_fhn_reef", "Bioluminescent Reef", "An excitable reef: glowing pulses from pacemakers, fading afterglow"],
    ["am_rayleigh_benard", "Convection Cells", "Rayleigh-Benard rolls: hot plumes rise, cold ones sink, cells merge and split"],
    ["am_lensing_caustics", "Lensing Caustics", "Drifting gravitational lenses fold background light into caustics"],
    ["am_reconnection_aurora", "Reconnection Aurora", "Magnetic islands coalesce on a current sheet in reconnection bursts"],
    ["am_cahn_hilliard", "Demixing Fluid", "Two fluids separate into domains, coarsen, then remix as it warms"],
    ["am_lorenz_lattice", "Lorenz Lattice", "A chain of Lorenz butterflies drifting between sync and chaos"],
    ["am_supernumerary_rainbow", "Supernumerary Rainbow", "Airy-theory rainbow with fringe bows inside and a dark band outside"],
    ["am_ocean_spectrum", "Open Ocean", "A wind sea from a real wave spectrum; steep crests break into foam"],
    ["am_ising_domains", "Magnetic Domains", "Ising spins form domains that grow when cold and dissolve when warm"],
    ["am_gray_scott_pulses", "Gray-Scott Pulses", "Reaction-diffusion pulses that split until they fill the strip, then die back"],
    ["am_cmb_anisotropy", "Cosmic Glow", "A soft mottled glow drifting by like the afterglow of the early universe"],
    ["am_dyson_swarm", "Eclipse Transits", "A bright star dims as tiny orbiting shapes pass in front of it"],
    ["am_hawking_radiation", "Starlight Horizon", "Sparks drift out from a dark core that slowly shrinks and flares away"],
    ["am_penrose_quasicrystal", "Kaleidoscope Shimmer", "Patterns that shift and rearrange forever without repeating"],
    ["am_elementary_automaton", "Woven Tapestry", "Threads of light weave intricate patterns that slowly unfold"],
    ["am_brownian_ratchet", "Candlelight Drift", "Gentle specks of light jiggle and creep slowly along the strip"],
    ["am_mycelial_transport", "Forest Roots", "Soft pulses of light flow back and forth through a living root"],
    ["am_magnetar_quake", "Supernova Afterglow", "A distant burst of light that lingers and fades with a slow shimmer"],
    ["am_nucleosynthesis", "Genesis Dawn", "Bands of color shift and settle as a newborn world cools"],
    ["am_langevin_bath", "Warm Hearth", "Warmth glows in from both ends and flickers softly through the middle"],
    ["am_topological_edge", "Twilight Bookends", "Light gathers at both ends of the strip, then melts into the middle"],
    ["am_biophotons", "Deep Sea Bioluminescence", "Tiny sparks drift up from glowing clusters in the dark"],
    ["am_oort_cloud", "Comet Dust", "Comets drift in from the edges, flare with long tails and glide back out"],
    ["am_second_sound", "Thermal Waves", "Slow warm waves roll from one end with faint quick ripples alongside"],
    ["am_chiral_nematic", "Iridescent Silk", "Shimmering bands of color slide and shift like silk catching the light"],
    ["am_spin_glass", "Stained Glass", "Patches of color settle into place, with bright seams where they clash"],
    ["am_entropy_fluctuation", "Breathing Mist", "A calm mist that now and then gathers into a pattern and lets it go"],
    ["am_dissipative_structure", "Zebra Dunes", "Stripes slowly rise out of a smooth glow and fade back again"],
    ["am_pulsar_glitch", "Lighthouse Beacon", "A steady beacon pulses gently, drifting and jolting now and then"],
    ["am_ionization_front", "Nebula Bloom", "A glowing bubble swells around a new star and fades when it dies"],
    ["am_lily_pond", "Lily Pond", "Moonlight shimmers between lily pads as soft rings drift across still water"],
    ["am_rangoli_bloom", "Rangoli Bloom", "A coloured rangoli is drawn out from the centre, then gently blows away"],
    ["am_frost_ferns", "Frost Ferns", "Feathery frost creeps across the strip, glinting as it grows, then thaws"],
    ["am_sunbeam_prism", "Sunbeam Prism", "A soft spectrum of sunlight drifts across the strip with dust motes twinkling in it"],
    ["am_watercolor_bleed", "Watercolor Bleed", "Drops of colour bleed outward with feathered edges and mingle as they dry"],
    ["am_cherry_blossom", "Cherry Blossom Fall", "Pale petals tumble down the strip and settle into a soft drift of blossom"],
    ["am_moon_phases", "Moon Phases", "The moon waxes to full and wanes again, with faint earthshine on its dark side"],
    ["am_singing_bowl", "Singing Bowl", "A struck bowl hums and its glowing nodes turn slowly as the tone fades"],
    ["am_monsoon_clouds", "Monsoon Clouds", "Heavy clouds roll overhead, lit now and then by soft distant lightning"],
    ["am_opal_fire", "Opal Fire", "Flecks of colour flash inside a milky stone as it slowly turns in the light"],
  ],
};

class WledPeekSync {
  constructor(app, host = '192.168.1.100') {
    this.app = app;
    this.host = host;
    this.ws = null;
    this.active = false;
    this.reconnectTimer = null;
  }

  setHost(host) {
    if (host && this.host !== host) {
      this.host = host;
      if (this.active) {
        this.stop();
        this.start();
      }
    }
  }

  start() {
    if (this.active) return;
    this.active = true;
    this._connect();
  }

  stop() {
    this.active = false;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.ws) {
      try {
        if (this.ws.readyState === WebSocket.OPEN) {
          this.ws.send('{"lv":false}');
        }
        this.ws.close();
      } catch (e) {}
      this.ws = null;
    }
  }

  _connect() {
    if (!this.active) return;
    try {
      this.ws = new WebSocket(`ws://${this.host}/ws`);
      this.ws.binaryType = 'arraybuffer';
      this.ws.onopen = () => {
        try {
          this.ws.send('{"lv":true}');
        } catch (e) {}
      };
      this.ws.onmessage = (evt) => {
        if (!this.active) return;
        if (evt.data instanceof ArrayBuffer) {
          const bytes = new Uint8Array(evt.data);
          // Layout: b'L' (0x4C), version (1 or 2), then RGB triples
          if (bytes.length >= 2 && bytes[0] === 0x4C) {
            const start = bytes[1] === 2 ? 4 : 2;
            const count = this.app.stripCount || 148;
            const rgb = bytes.subarray(start, start + count * 3);
            if (rgb.length > 0) {
              this.app.stripFrame = rgb;
              this.app.stripDirty = true;
              this.app.drawStrip(this.app.dom.virtualLedStrip);
              if (this.app.dom.theaterOverlay?.classList.contains('active')) {
                this.app.drawStrip(this.app.dom.theaterStrip);
              }
            }
          }
        }
      };
      this.ws.onclose = () => {
        this.ws = null;
        if (this.active) {
          this.reconnectTimer = setTimeout(() => this._connect(), 2000);
        }
      };
      this.ws.onerror = () => {
        try { this.ws?.close(); } catch (e) {}
      };
    } catch (e) {
      if (this.active) {
        this.reconnectTimer = setTimeout(() => this._connect(), 3000);
      }
    }
  }
}

class LuminaStation {
  constructor() {
    this.ws = null;
    this.connected = false;
    this.telemetry = null;
    this.palettes = {};
    
    // Canvas & Render Setup
    this.canvas = document.getElementById('spectrumCanvas');
    this.ctx = this.canvas.getContext('2d');
    this.peaks = new Array(32).fill(0);
    this.peakDecay = 0.015;

    // Throttle & cache state
    this.sliderDebounce = null;
    this.lastArtUrl = "";
    this.lastMode = null;
    this.lastPalette = null;
    this.lastTrackTitle = null;

    // DOM Elements Cache
    this.dom = {
      bleBadge: document.getElementById('bleStatusBadge'),
      bleLabel: document.getElementById('bleStatusText'),
      audioBadge: document.getElementById('audioStatusBadge'),
      wakeStripBtn: document.getElementById('wakeStripBtn'),
      wakeBtnLabel: document.getElementById('wakeBtnLabel'),
      masterPowerBtn: document.getElementById('masterPowerBtn'),
      powerBtnLabel: document.getElementById('powerBtnLabel'),
      nowPlayingCard: document.getElementById('nowPlayingCard'),
      albumArtWrapper: document.getElementById('albumArtWrapper'),
      albumArtImg: document.getElementById('albumArtImg'),
      artPulseRing: document.getElementById('artPulseRing'),
      musicNoteIcon: document.getElementById('musicNoteIcon'),
      trackTitle: document.getElementById('trackTitle'),
      trackArtist: document.getElementById('trackArtist'),
      trackAlbum: document.getElementById('trackAlbum'),
      trackProgressBar: document.getElementById('trackProgressBar'),
      timeCurrent: document.getElementById('timeCurrent'),
      timeTotal: document.getElementById('timeTotal'),
      virtualLedStrip: document.getElementById('virtualLedStrip'),
      liveRgbLabel: document.getElementById('liveRgbLabel'),
      stripFloorGlow: document.getElementById('stripFloorGlow'),
      dualZoneHud: document.getElementById('dualZoneHud'),
      zone1Badge: document.getElementById('zone1Badge'),
      zone2Badge: document.getElementById('zone2Badge'),
      zone1Desc: document.getElementById('zone1Desc'),
      zone2Desc: document.getElementById('zone2Desc'),
      zone1MeterFill: document.getElementById('zone1MeterFill'),
      zone2MeterFill: document.getElementById('zone2MeterFill'),
      zoneModeTag: document.getElementById('zoneModeTag'),
      activeModeBadge: document.getElementById('activeModeBadge'),
      rmsMeterText: document.getElementById('rmsMeterText'),
      gaugeKick: document.getElementById('gaugeKick'),
      kickStatusText: document.getElementById('kickStatusText'),
      gaugeVocal: document.getElementById('gaugeVocal'),
      vocalStatusText: document.getElementById('vocalStatusText'),
      gaugeTension: document.getElementById('gaugeTension'),
      tensionStatusText: document.getElementById('tensionStatusText'),
      gaugeDrop: document.getElementById('gaugeDrop'),
      dropStatusText: document.getElementById('dropStatusText'),
      palettesContainer: document.getElementById('palettesContainer'),
      activePaletteName: document.getElementById('activePaletteName'),
      colorPreviewDot: document.getElementById('colorPreviewDot'),
      colorHexText: document.getElementById('colorHexText'),
      hsvWheel: document.getElementById('hsvWheel'),
      hsvValue: document.getElementById('hsvValue'),
      hexInput: document.getElementById('hexInput'),
      rgbR: document.getElementById('rgbR'),
      rgbG: document.getElementById('rgbG'),
      rgbB: document.getElementById('rgbB'),
      brightnessSlider: document.getElementById('brightnessSlider'),
      brightnessValText: document.getElementById('brightnessValText'),
      sensitivitySlider: document.getElementById('sensitivitySlider'),
      sensitivityValText: document.getElementById('sensitivityValText'),
      speedSlider: document.getElementById('speedSlider'),
      speedValText: document.getElementById('speedValText'),
      smoothnessSlider: document.getElementById('smoothnessSlider'),
      smoothnessValText: document.getElementById('smoothnessValText'),
      dropStrobeToggle: document.getElementById('dropStrobeToggle'),
      idleBreatheToggle: document.getElementById('idleBreatheToggle'),
      tabAppEffects: document.getElementById('tabAppEffects'),
      tabCustom: document.getElementById('tabCustomEffects'),
      tabWledEffects: document.getElementById('tabWledEffects'),
      tabColors: document.getElementById('tabColors'),
      tabDynamics: document.getElementById('tabDynamics'),
      appEffectsTabContent: document.getElementById('appEffectsTabContent'),
      customTabContent: document.getElementById('customEffectsTabContent'),
      customPaletteSelect: document.getElementById('customPaletteSelect'),
      customPaletteSwatch: document.getElementById('customPaletteSwatch'),
      dockPaletteItem: document.getElementById('dockPaletteItem'),
      wledEffectsTabContent: document.getElementById('wledEffectsTabContent'),
      colorsTabContent: document.getElementById('colorsTabContent'),
      dynamicsTabContent: document.getElementById('dynamicsTabContent'),
      headerBrightnessSlider: document.getElementById('headerBrightnessSlider'),
      headerBrightnessVal: document.getElementById('headerBrightnessVal'),
      btnTheaterMode: document.getElementById('btnTheaterMode'),
      theaterOverlay: document.getElementById('theaterOverlay'),
      exitTheaterBtn: document.getElementById('exitTheaterBtn'),
      theaterBrightnessSlider: document.getElementById('theaterBrightnessSlider'),
      theaterBrightnessVal: document.getElementById('theaterBrightnessVal'),
      theaterTitle: document.getElementById('theaterTitle'),
      theaterArtist: document.getElementById('theaterArtist'),
      theaterArtImg: document.getElementById('theaterArtImg'),
      theaterArtHalo: document.getElementById('theaterArtHalo'),
      theaterCanvas: document.getElementById('theaterCanvas'),
      theaterStrip: document.getElementById('theaterStrip'),
      theaterModeBadge: document.getElementById('theaterModeBadge'),
      theaterEmotionBadge: document.getElementById('theaterEmotionBadge'),
      theaterRgbBadge: document.getElementById('theaterRgbBadge'),
      btnOpenShortcuts: document.getElementById('btnOpenShortcuts'),
      shortcutsModal: document.getElementById('shortcutsModal'),
      closeShortcutsBtn: document.getElementById('closeShortcutsBtn'),
      persistentQuickDock: document.getElementById('persistentQuickDock'),
      dockActiveMode: document.getElementById('dockActiveMode'),
      dockActivePalette: document.getElementById('dockActivePalette'),
      dockBrightnessSlider: document.getElementById('dockBrightnessSlider'),
      dockBrightnessVal: document.getElementById('dockBrightnessVal'),
      dockSensitivitySlider: document.getElementById('dockSensitivitySlider'),
      dockSensitivityVal: document.getElementById('dockSensitivityVal'),
      dockSpeedSlider: document.getElementById('dockSpeedSlider'),
      dockSpeedVal: document.getElementById('dockSpeedVal'),
      toggleDockCollapseBtn: document.getElementById('toggleDockCollapseBtn'),
      radarTargetDot: document.getElementById('radarTargetDot'),
      toastContainer: document.getElementById('toastContainer'),
      copyRgbBtn: document.getElementById('copyRgbBtn'),
      copyHexBadge: document.getElementById('copyHexBadge'),
      rgbColorChip: document.getElementById('rgbColorChip'),
      hwPatternsGrid: document.getElementById('hwPatternsGrid'),
      hwMusicReactiveToggle: document.getElementById('hwMusicReactiveToggle'),
      hwLiveSpeedDot: document.getElementById('hwLiveSpeedDot'),
      hwLiveSpeedNum: document.getElementById('hwLiveSpeedNum'),
      hwSpeedRampFill: document.getElementById('hwSpeedRampFill'),
      hwSpeedModeTag: document.getElementById('hwSpeedModeTag'),
      hwSpeedModePills: document.getElementById('hwSpeedModePills'),
      hwModePillButtons: document.querySelectorAll('.hw-mode-pill'),
      hwBaseSpeedSlider: document.getElementById('hwBaseSpeedSlider'),
      hwBaseSpeedVal: document.getElementById('hwBaseSpeedVal'),
      effectSearchInput: document.getElementById('effectSearchInput'),
      clearSearchBtn: document.getElementById('clearSearchBtn'),
      btnPrevPattern: document.getElementById('btnPrevPattern'),
      btnNextPattern: document.getElementById('btnNextPattern'),
      btnRandomPattern: document.getElementById('btnRandomPattern'),
      patternJumpInput: document.getElementById('patternJumpInput'),
      effectsCategoryChips: document.getElementById('effectsCategoryChips'),
      effectsCountLabel: document.getElementById('effectsCountLabel'),
      activeHwPatternBadge: document.getElementById('activeHwPatternBadge'),
      favCount: document.getElementById('favCount'),
      merQuadrantText: document.getElementById('merQuadrantText'),
      merCoordsText: document.getElementById('merCoordsText'),
      antiStrobeBadge: document.getElementById('antiStrobeBadge'),
      circadianBadge: document.getElementById('circadianBadge'),
      currentColorOrderBadge: document.getElementById('currentColorOrderBadge'),
      colorOrderPills: document.getElementById('colorOrderPills'),
      activeWledBadge: document.getElementById('activeWledBadge'),
      wledSpeedSlider: document.getElementById('wledSpeedSlider'),
      wledSpeedVal: document.getElementById('wledSpeedVal'),
      wledIntensitySlider: document.getElementById('wledIntensitySlider'),
      wledIntensityVal: document.getElementById('wledIntensityVal'),
      wledSearchInput: document.getElementById('wledSearchInput'),
      clearWledSearchBtn: document.getElementById('clearWledSearchBtn'),
      btnPrevWled: document.getElementById('btnPrevWled'),
      btnNextWled: document.getElementById('btnNextWled'),
      btnRandomWled: document.getElementById('btnRandomWled'),
      wledJumpInput: document.getElementById('wledJumpInput'),
      wledCategoryChips: document.getElementById('wledCategoryChips'),
      wledCountLabel: document.getElementById('wledCountLabel'),
      wledEffectsGrid: document.getElementById('wledEffectsGrid'),
      wledFavCount: document.getElementById('wledFavCount'),
    };

    // 210 Factory Hardware Patterns State
    this.patterns = [];
    this.currentCategory = 'all';
    this.searchQuery = '';
    this.currentPatternId = 1;
    this.favorites = new Set(JSON.parse(localStorage.getItem('lumina_hw_favs') || '[]'));
    this.activePatternData = null;
    this.virtualHwPhase = 0;
    this.virtualStripWasPattern = false;

    // WLED 220 Hardware Effects State
    this.wledEffects = [];
    this.wledPalettes = [];
    this.currentWledFx = 0;
    this.currentWledCategory = 'all';
    this.wledSearchQuery = '';
    this.wledFavorites = new Set(JSON.parse(localStorage.getItem('lumina_wled_favs') || '[]'));

    // Dynamic Album Palette & Sync State
    this.albumSyncEnabled = true;
    this.lastArtKey = '';
    this.beatPulseTimer = null;

    this.initVirtualStrip();
    this.initCanvasDPI();
    this.renderCustomEffects();
    this.initTabs();
    this.initSegPills();
    this.initHeaderMenu();
    this.initEventListeners();
    this.initKeyboardSelection();
    this.fetchPalettes();
    this.fetchPatterns();
    this.fetchWledEffects();
    this.connectWebSocket();
    this.startCanvasLoop();
  }

  /* -------------------------------------------------------------------------
   * Virtual Hardware LED Strip Generator with Dual-Zone Mapping
   * ------------------------------------------------------------------------- */
  initVirtualStrip() {
    this.stripFrame = null;
    this.stripDirty = true;
    this.ledRgb = [133, 133, 139];
    // Frames carry LED duty cycle. This undoes the strip's gamma 2.4 so the screen shows what the eye sees.
    this.dutyToDisplay = new Uint8ClampedArray(256);
    for (let i = 0; i < 256; i++) {
      this.dutyToDisplay[i] = Math.round(255 * Math.pow(i / 255, 1 / 2.4));
    }
    this.stripSpill = document.createElement('canvas');
    this.stripSpill.height = 1;
    this.stripNote = document.getElementById('stripNote');
    this.stripTargetLabel = document.getElementById('stripTargetLabel');
    this.footerTarget = document.getElementById('footerTarget');
    this.wledPeekSync = new WledPeekSync(this, '192.168.1.100');
  }

  prettyMode(mode) {
    if (this.customFxNames?.[mode]) return this.customFxNames[mode];
    const text = String(mode || '').replace(/^(?:hw_pattern_|pattern_)/, '#').replace(/_/g, ' ').replace(/:/g, ' ');
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  /* Decodes the frame last sent to the strip. Older output paths send no frame, so zones stand in. */
  updateStripFrame(data) {
    const count = data.num_leds || 148;
    let rgb = null;
    // A frame older than this is history, not the strip's state: show nothing rather than it.
    const stale = data.strip_age_ms != null && data.strip_age_ms > 500;
    const sameFrame = data.strip_seq != null && data.strip_seq === this.lastStripSeq
      && data.strip_kind === this.lastStripKind && !stale;
    this.lastStripSeq = stale ? null : data.strip_seq;
    this.lastStripKind = data.strip_kind;
    if (sameFrame && this.stripFrame) {
      rgb = this.stripFrame;      // unchanged frame: skip the base64 decode
    } else if (data.strip && !stale) {
      const raw = atob(data.strip);
      rgb = new Uint8ClampedArray(raw.length);
      // LUMINA's own frames are duty values; WLED's live frames are already display values.
      const lut = data.strip_kind === 'wled' ? null : this.dutyToDisplay;
      for (let i = 0; i < raw.length; i++) {
        const v = raw.charCodeAt(i);
        rgb[i] = lut ? lut[v] : v;
      }
    } else if (data.strip === undefined && !stale && data.power && data.z1_rgb && data.z2_rgb) {
      rgb = new Uint8ClampedArray(count * 3);
      for (let i = 0; i < count; i++) rgb.set(i < count / 2 ? data.z1_rgb : data.z2_rgb, i * 3);
    }
    const changed = rgb !== this.stripFrame;
    this.stripFrame = rgb;
    this.stripCount = count;
    if (changed) this.stripDirty = true;

    let best = -1;
    let led = null;
    if (rgb) {
      for (let i = 0; i + 2 < rgb.length; i += 3) {
        const sum = rgb[i] + rgb[i + 1] + rgb[i + 2];
        if (sum > best) {
          best = sum;
          led = i;
        }
      }
    }
    if (best > 60) this.ledRgb = [rgb[led], rgb[led + 1], rgb[led + 2]];
    else if (!rgb) this.ledRgb = [133, 133, 139];
    document.documentElement.style.setProperty('--led-rgb', this.ledRgb.join(', '));
    if (this.dom.liveRgbLabel) this.dom.liveRgbLabel.textContent = rgb ? `RGB(${this.ledRgb.join(', ')})` : '';

    if (this.stripNote) {
      let note = '';
      if (!data.power) note = 'Off';
      else if (data.strip === null && data.wled_native_fx !== null && data.wled_native_fx !== undefined) {
        note = `WLED is drawing ${data.wled_native_fx_name || 'an effect'} itself, so there is no frame to show`;
      } else if (stale) note = 'Preview frame is out of date';
      else if (!rgb) note = 'Waiting for the first frame';
      else if (data.strip_kind === 'wled') note = "WLED live view (approximate; the strip's own effect)";
      else if (data.strip_kind === 'duty') note = 'Frame as sent to WLED (strip brightness and WLED gamma not applied)';
      this.stripNote.textContent = note;
    }
    const where = data.output_mode === 'wled' ? `WLED ${data.target_host || ''}` : (data.target_host || '');
    if (this.stripTargetLabel) this.stripTargetLabel.textContent = `${count} LEDs, ${where}`;
    if (this.footerTarget) this.footerTarget.textContent = `${where}, ${count} LEDs`;
  }

  renderTimeline() {
    const t = this.timeline;
    if (!t) return;
    const pos = Math.min(t.dur, t.pos + (t.playing ? (performance.now() - t.at) / 1000 : 0));
    const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
    this.dom.timeCurrent.textContent = fmt(pos);
    this.dom.timeTotal.textContent = fmt(t.dur);
    this.dom.trackProgressBar.style.transition = t.playing ? 'width 1s linear' : 'none';
    this.dom.trackProgressBar.style.width = `${(pos / t.dur) * 100}%`;
  }

  drawStrip(canvas) {
    if (!canvas || !canvas.clientWidth) return;
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext('2d');
    // Right-to-Left: mirror horizontally so LED 1 sits on the right, as on the real strip.
    if (this.reverseDirection) ctx.setTransform(-dpr, 0, 0, dpr, w * dpr, 0);
    else ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const count = this.stripCount || 148;
    const frame = this.stripFrame;
    const pitch = w / count;
    const ledH = Math.max(6, Math.round(h * 0.11));
    const y = Math.round((h - ledH) / 2);

    // Light falling on the surface around the strip: the frame itself, stretched and faded out.
    if (frame) {
      const spill = this.stripSpill;
      if (spill.width !== count) spill.width = count;
      const sctx = spill.getContext('2d');
      const img = sctx.createImageData(count, 1);
      for (let i = 0; i < count; i++) {
        img.data[i * 4] = frame[i * 3];
        img.data[i * 4 + 1] = frame[i * 3 + 1];
        img.data[i * 4 + 2] = frame[i * 3 + 2];
        img.data[i * 4 + 3] = 255;
      }
      sctx.putImageData(img, 0, 0);
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = 'high';
      ctx.globalAlpha = 0.5;
      ctx.drawImage(spill, 0, 0, w, h);
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = 'destination-in';
      const fade = ctx.createLinearGradient(0, 0, 0, h);
      fade.addColorStop(0, 'rgba(0,0,0,0)');
      fade.addColorStop(0.5, 'rgba(0,0,0,1)');
      fade.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = fade;
      ctx.fillRect(0, 0, w, h);
      ctx.globalCompositeOperation = 'source-over';
    }

    // Snap every LED edge to a whole device pixel so the strip stays crisp at any width.
    const gap = pitch >= 4 ? 1 : 0;
    const edge = (i) => Math.round(i * pitch * dpr) / dpr;
    const ledX = (i) => edge(i);
    const ledW = (i) => Math.max(edge(i + 1) - edge(i) - gap, 1 / dpr);
    ctx.fillStyle = '#232325';
    for (let i = 0; i < count; i++) ctx.fillRect(ledX(i), y, ledW(i), ledH);
    if (frame) {
      for (let i = 0; i < count; i++) {
        const r = frame[i * 3];
        const g = frame[i * 3 + 1];
        const b = frame[i * 3 + 2];
        if (r || g || b) {
          ctx.fillStyle = `rgb(${r},${g},${b})`;
          ctx.fillRect(ledX(i), y, ledW(i), ledH);
        }
      }
    }
  }

  initTheaterStrip() {}

  /* Cards act as buttons: reachable by Tab, chosen with Enter or Space, and announced as pressed. */
  makeSelectable(el) {
    el.setAttribute('role', 'button');
    el.tabIndex = 0;
    el.setAttribute('aria-pressed', el.classList.contains('active') ? 'true' : 'false');
  }

  initKeyboardSelection() {
    document.addEventListener('keydown', (e) => {
      const el = e.target;
      if (!(el instanceof HTMLElement) || el.getAttribute('role') !== 'button') return;
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        el.click();
      }
    });
    new MutationObserver((changes) => {
      for (const change of changes) {
        const el = change.target;
        if (el.getAttribute('role') === 'button') {
          el.setAttribute('aria-pressed', el.classList.contains('active') ? 'true' : 'false');
        }
      }
    }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ['class'] });
    document.querySelectorAll('.mode-card').forEach((modeCard) => this.makeSelectable(modeCard));
  }

  /* Segmented controls: one pill slides under the active segment on a critically damped
     spring (CSS transitions retarget from the on-screen value, so it stays interruptible). */
  initSegPills() {
    const groups = [...document.querySelectorAll('.effects-tabs-nav, .custom-subtabs')];
    const sync = () => groups.forEach(g => this.syncPill(g));
    // Segment widths change with breakpoints (labels collapse to icons) and web-font loads.
    const ro = new ResizeObserver(sync);
    groups.forEach(g => g.querySelectorAll('[role="tab"]').forEach(b => ro.observe(b)));
    document.fonts?.ready.then(sync);
    sync();
  }

  syncPill(group) {
    const pill = group?.querySelector(':scope > .seg-pill');
    const btn = group?.querySelector(':scope > [role="tab"].active');
    if (!pill || !btn || !btn.offsetWidth) return;  // hidden tab panel: resync when shown
    pill.style.setProperty('--pill-x', `${btn.offsetLeft}px`);
    pill.style.setProperty('--pill-y', `${btn.offsetTop}px`);
    pill.style.setProperty('--pill-w', `${btn.offsetWidth}px`);
    pill.style.setProperty('--pill-h', `${btn.offsetHeight}px`);
    if (!group.classList.contains('has-pill')) {
      // First placement lands without travel; the spring only drives later changes.
      void pill.offsetWidth;
      group.classList.add('has-pill');
    }
  }

  /* Narrow windows fold the header's status and actions into a popover anchored to its button. */
  initHeaderMenu() {
    const btn = document.getElementById('headerMenuBtn');
    const menu = document.getElementById('headerMenu');
    const header = btn?.closest('.app-header');
    if (!btn || !menu || !header) return;
    const setOpen = (open, refocus = false) => {
      header.classList.toggle('menu-open', open);
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      if (!open && refocus) btn.focus();
    };
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      setOpen(!header.classList.contains('menu-open'));
    });
    document.addEventListener('pointerdown', (e) => {
      if (header.classList.contains('menu-open') && !menu.contains(e.target) && !btn.contains(e.target)) setOpen(false);
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && header.classList.contains('menu-open')) {
        e.stopPropagation();
        setOpen(false, true);
      }
    }, true);
    // Widening past the breakpoint returns the items to the header; drop the open state with it.
    window.matchMedia('(max-width: 759.98px)').addEventListener('change', (mq) => { if (!mq.matches) setOpen(false); });
  }

  initCanvasDPI() {
    const dpr = window.devicePixelRatio || 1;
    const rect = this.canvas.getBoundingClientRect();
    this.canvas.width = (rect.width || 640) * dpr;
    this.canvas.height = (rect.height || 140) * dpr;
    this.ctx.scale(dpr, dpr);
    this.canvasDisplayWidth = rect.width || 640;
    this.canvasDisplayHeight = rect.height || 140;

    window.addEventListener('resize', () => {
      const newRect = this.canvas.getBoundingClientRect();
      this.canvas.width = (newRect.width || 640) * dpr;
      this.canvas.height = (newRect.height || 140) * dpr;
      this.ctx.scale(dpr, dpr);
      this.canvasDisplayWidth = newRect.width || 640;
      this.canvasDisplayHeight = newRect.height || 140;
    });
  }

  /* -------------------------------------------------------------------------
   * Custom Effects: palette-sampled effects in three groups, cards built from CUSTOM_FX
   * ------------------------------------------------------------------------- */
  renderCustomEffects() {
    this.customFxNames = {};
    let total = 0;
    Object.entries(CUSTOM_FX).forEach(([group, list]) => {
      total += list.length;
      const chip = document.getElementById(`customCount_${group}`);
      if (chip) chip.textContent = list.length;
      const grid = document.getElementById(`customGroup_${group}`);
      if (!grid) return;
      grid.innerHTML = '';
      list.forEach(([key, title, tagline]) => {
        this.customFxNames[key] = title;
        const card = document.createElement('div');
        card.className = 'mode-card';
        card.dataset.mode = key;
        card.id = `modeCard_${key}`;
        card.setAttribute('role', 'button');
        card.setAttribute('tabindex', '0');
        card.setAttribute('aria-pressed', 'false');
        card.innerHTML = '<div class="mode-card-top"><span class="mode-indicator"></span></div>'
          + '<div class="mode-card-body"><h3 class="mode-title"></h3><p class="mode-tagline"></p></div>';
        card.querySelector('.mode-title').textContent = title;
        card.querySelector('.mode-tagline').textContent = tagline;
        grid.appendChild(card);
      });
    });
    const tabCount = document.getElementById('customTabCount');
    if (tabCount) tabCount.textContent = total;
  }

  /* -------------------------------------------------------------------------
   * Tabs: Pattern Library, Custom Effects (3 groups), WLED Effects, Colors, Tuning
   * ------------------------------------------------------------------------- */
  initTabs() {
    const tabs = [
      { btn: this.dom.tabAppEffects, content: this.dom.appEffectsTabContent },
      { btn: this.dom.tabCustom, content: this.dom.customTabContent },
      { btn: this.dom.tabWledEffects, content: this.dom.wledEffectsTabContent },
      { btn: this.dom.tabColors, content: this.dom.colorsTabContent },
      { btn: this.dom.tabDynamics, content: this.dom.dynamicsTabContent },
    ];

    const setTab = (targetBtn, targetContent) => {
      tabs.forEach(t => {
        t.btn?.classList.remove('active');
        t.btn?.setAttribute('aria-selected', 'false');
        t.content?.classList.remove('active');
      });
      targetBtn?.classList.add('active');
      targetBtn?.setAttribute('aria-selected', 'true');
      targetContent?.classList.add('active');
      this.syncPill(targetBtn?.parentElement);
      this.renderPaletteSelect();
    };

    // Arrow keys, Home and End move between tabs, as in a native tab bar.
    const tabBtns = tabs.map(t => t.btn).filter(Boolean);
    tabBtns.forEach((btn, i) => {
      btn.addEventListener('keydown', (e) => {
        const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabBtns.length - 1 }[e.key];
        if (next === undefined) return;
        e.preventDefault();
        const target = tabBtns[(next + tabBtns.length) % tabBtns.length];
        target.focus();
        target.click();
      });
    });

    // Tabs exclusively switch the UI view without modifying effects (e.stopPropagation)
    this.dom.tabAppEffects?.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      setTab(this.dom.tabAppEffects, this.dom.appEffectsTabContent);
    });

    this.dom.tabCustom?.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      setTab(this.dom.tabCustom, this.dom.customTabContent);
    });

    this.dom.tabWledEffects?.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      setTab(this.dom.tabWledEffects, this.dom.wledEffectsTabContent);
    });

    this.dom.tabColors?.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      setTab(this.dom.tabColors, this.dom.colorsTabContent);
    });

    this.dom.tabDynamics?.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      setTab(this.dom.tabDynamics, this.dom.dynamicsTabContent);
    });

    // Custom Effects groups: Audio Reactive / Motion Streams / Ambient (view only)
    const subBtns = [...document.querySelectorAll('.custom-subtabs .subtab-btn')];
    const setGroup = (btn) => {
      subBtns.forEach(b => {
        const on = b === btn;
        b.classList.toggle('active', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
        document.getElementById(`customGroup_${b.dataset.group}`)?.classList.toggle('active', on);
      });
      this.syncPill(btn.parentElement);
    };
    subBtns.forEach((btn, i) => {
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        setGroup(btn);
      });
      btn.addEventListener('keydown', (e) => {
        const next = { ArrowRight: i + 1, ArrowLeft: i - 1 }[e.key];
        if (next === undefined) return;
        e.preventDefault();
        const target = subBtns[(next + subBtns.length) % subBtns.length];
        target.focus();
        setGroup(target);
      });
    });
  }

  /* -------------------------------------------------------------------------
   * Contextual In-Tab Palettes Loader (16 Cinema-Grade Palettes)
   * ------------------------------------------------------------------------- */
  async fetchPalettes() {
    try {
      const res = await fetch('/api/palettes');
      this.palettes = await res.json();
      this.renderPalettePills();
    } catch (e) {
      console.warn("Could not fetch palettes:", e);
    }
  }

  renderPalettePills() {
    this.renderPaletteSelect();
  }

  /* The dock's palette picker follows the tab: Cinema palettes on Custom Effects, WLED's own
     palettes on WLED Effects, hidden on Pattern Library (factory IC colours). Colors and Tuning
     show whichever catalog is driving the strip right now. */
  paletteContext() {
    const id = document.querySelector('.effects-tabs-nav .tab-btn.active')?.id;
    if (id === 'tabAppEffects') return 'none';
    if (id === 'tabWledEffects') return 'wled';
    if (id === 'tabCustomEffects') return 'custom';
    return this.wledNativeActive ? 'wled' : 'custom';
  }

  wledPaletteName(id) {
    const list = this.wledPalettes || [];
    const pal = list.find((p, i) => Number(p?.id ?? i) === Number(id));
    return pal === undefined ? '' : String(pal.name ?? pal).replace(/^(#\s*\d+\s*|\*\s*)/, '');
  }

  renderPaletteSelect() {
    const select = this.dom.customPaletteSelect;
    if (!select) return;
    const ctx = this.paletteContext();
    if (this.dom.dockPaletteItem) this.dom.dockPaletteItem.hidden = ctx === 'none';
    if (ctx !== 'none' && select.dataset.ctx !== ctx) {
      const opts = ctx === 'wled'
        ? (this.wledPalettes || []).map((p, i) => [String(p?.id ?? i), this.wledPaletteName(p?.id ?? i)])
        : Object.entries(this.palettes || {}).filter(([k]) => k !== 'album').map(([k, p]) => [k, p.name || k]);
      select.innerHTML = '';
      opts.forEach(([value, label]) => select.add(new Option(label, value)));
      if (opts.length) select.dataset.ctx = ctx;
      else delete select.dataset.ctx;   // catalog not loaded yet: rebuild when it arrives
    }
    if (!select.dataset.bound) {
      select.dataset.bound = '1';
      select.addEventListener('change', (e) => {
        if (select.dataset.ctx === 'wled') {
          this.wledPal = parseInt(e.target.value, 10) || 0;
          this.sendAction({ action: 'set_wled_palette', palette: this.wledPal });
          this.showToast(`WLED palette: ${this.wledPaletteName(this.wledPal)}`);
          this.syncPaletteSelect();
        } else {
          this.selectPalette(e.target.value, 'custom');
        }
      });
    }
    this.syncPaletteSelect();
  }

  /* Selected value, swatch and dock label always show what is actually running. */
  syncPaletteSelect() {
    const select = this.dom.customPaletteSelect;
    const ctx = select?.dataset.ctx;
    const key = this.activePalette || this.lastPalette || 'tokyo_midnight';
    if (select && document.activeElement !== select) {
      const want = ctx === 'wled' ? String(this.wledPal ?? 0) : key;
      if ([...select.options].some(o => o.value === want)) select.value = want;
    }
    const stops = ctx === 'custom' ? this.palettes?.[key]?.hex_stops : null;
    if (this.dom.customPaletteSwatch) {
      this.dom.customPaletteSwatch.style.background = stops?.length ? `linear-gradient(90deg, ${stops.join(', ')})` : '';
    }
    if (this.dom.dockActivePalette) {
      this.dom.dockActivePalette.textContent = this.wledNativeActive
        ? `WLED ${this.wledPal ?? 0} · ${this.wledPaletteName(this.wledPal ?? 0)}`
        : (this.palettes?.[key]?.name || key);
    }
  }

  selectPalette(key, tabName = '') {
    this.activePalette = key;
    this.lastPalette = key;
    const pName = this.palettes?.[key]?.name || key;
    this.updateActivePaletteLabels(key);
    this.showToast(`Palette: ${pName}`);
    this.sendAction({ action: 'set_palette', palette: key, tab: tabName });
  }

  updateActivePaletteLabels(key) {
    if (key) this.activePalette = key;
    this.syncPaletteSelect();
  }

  /* -------------------------------------------------------------------------
   * 210 Factory Hardware Patterns Explorer
   * ------------------------------------------------------------------------- */
  async fetchPatterns() {
    try {
      const res = await fetch('/api/patterns');
      this.patterns = await res.json();
      this.updateFavCount();
      this.updateCategoryCounts();
      this.renderPatterns();
      this.initPatternControls();
    } catch (e) {
      console.warn("Could not fetch 210 patterns:", e);
    }
  }

  updateCategoryCounts() {
    if (!this.dom.effectsCategoryChips || !this.patterns || !this.patterns.length) return;
    const catCounts = {};
    this.patterns.forEach(p => {
      catCounts[p.category] = (catCounts[p.category] || 0) + 1;
    });
    this.dom.effectsCategoryChips.querySelectorAll('.cat-chip').forEach(btn => {
      const cat = btn.dataset.category;
      if (cat === 'all') {
        btn.textContent = `All (${this.patterns.length})`;
      } else if (cat === 'favorites') {
        // Handled by updateFavCount
      } else if (catCounts[cat] !== undefined) {
        const emojiMatch = btn.textContent.match(/^([^\w(]+)/);
        const prefix = emojiMatch ? emojiMatch[1] : '';
        btn.textContent = `${prefix}${cat} (${catCounts[cat]})`;
      }
    });
  }

  updateFavCount() {
    if (this.dom.favCount) {
      this.dom.favCount.textContent = this.favorites.size;
    }
  }

  toggleFavorite(pid, e) {
    if (e) e.stopPropagation();
    if (this.favorites.has(pid)) {
      this.favorites.delete(pid);
    } else {
      this.favorites.add(pid);
    }
    localStorage.setItem('lumina_hw_favs', JSON.stringify(Array.from(this.favorites)));
    this.updateFavCount();

    const btn = document.getElementById(`hwFavBtn_${pid}`);
    if (btn) {
      btn.classList.toggle('favorited', this.favorites.has(pid));
    }
    if (this.currentCategory === 'favorites') {
      this.renderPatterns();
    }
  }

  renderPatterns() {
    if (!this.dom.hwPatternsGrid) return;
    const grid = this.dom.hwPatternsGrid;
    grid.innerHTML = '';

    const query = this.searchQuery.toLowerCase().trim();
    const category = this.currentCategory;

    const filtered = this.patterns.filter(p => {
      // Category filter
      if (category === 'favorites') {
        if (!this.favorites.has(p.id)) return false;
      } else if (category !== 'all') {
        if (p.category !== category) return false;
      }

      // Search query filter
      if (query) {
        const idMatch = `#${p.id}`.includes(query) || `${p.id}` === query;
        const nameMatch = p.name.toLowerCase().includes(query);
        const catMatch = p.category.toLowerCase().includes(query);
        const colorMatch = (p.colors || []).some(c => c.toLowerCase().includes(query));
        if (!idMatch && !nameMatch && !catMatch && !colorMatch) return false;
      }
      return true;
    });

    if (this.dom.effectsCountLabel) {
      this.dom.effectsCountLabel.textContent = `Showing ${filtered.length} of ${this.patterns.length} effects`;
    }

    if (filtered.length === 0) {
      const emptyMsg = document.createElement('div');
      emptyMsg.className = 'empty-patterns-msg';
      emptyMsg.textContent = `No effects match "${this.searchQuery}"`;
      grid.appendChild(emptyMsg);
      return;
    }

    filtered.forEach(p => {
      const card = document.createElement('div');
      const isActive = this.currentPatternId === p.id && (this.telemetry?.mode?.startsWith('hw_pattern_') || this.telemetry?.hardware_pattern_idx === p.id);
      card.className = `hw-card ${isActive ? 'active' : ''}`;
      this.makeSelectable(card);
      card.id = `hwCard_${p.id}`;
      card.dataset.id = p.id;

      const isFav = this.favorites.has(p.id);
      const dirSymbol = { forward: 'Forward', backward: 'Backward', split: 'Split' }[p.direction] || 'Pulse';

      const colorChipsHtml = (p.colors || []).map(hex => 
        `<span class="hw-color-dot" style="background: ${hex};"></span>`
      ).join('');

      card.innerHTML = `
        <div class="hw-card-top">
          <span class="hw-pid-badge">#${p.id}</span>
          <span class="hw-dir-badge">${dirSymbol}</span>
          <button class="hw-fav-btn ${isFav ? 'favorited' : ''}" id="hwFavBtn_${p.id}" title="${isFav ? 'Remove from favorites' : 'Add to favorites'}"><svg viewBox="0 0 24 24"><polygon points="12 3 14.8 8.9 21 9.8 16.5 14.2 17.6 20.5 12 17.5 6.4 20.5 7.5 14.2 3 9.8 9.2 8.9"></polygon></svg></button>
        </div>
        <div class="hw-card-title">${p.name}</div>
        <div class="hw-card-bottom">
          <div class="hw-color-chips">${colorChipsHtml}</div>
          <span class="hw-cat-tag">${p.category}</span>
        </div>
      `;

      card.querySelector('.hw-fav-btn').addEventListener('click', (e) => {
        this.toggleFavorite(p.id, e);
      });

      card.addEventListener('click', () => {
        this.activateHardwarePattern(p.id);
      });

      grid.appendChild(card);
    });
  }

  activateHardwarePattern(pid) {
    this.currentPatternId = pid;
    const pat = this.patterns.find(p => p.id === pid);
    if (pat) {
      this.activePatternData = pat;
    }
    const isReactive = this.dom.hwMusicReactiveToggle?.checked ?? true;
    const baseSpeed = parseInt(this.dom.hwBaseSpeedSlider?.value || 50);

    this.sendAction({
      action: 'set_hardware_pattern',
      id: pid,
      music_reactive: isReactive,
      speed: baseSpeed,
    });

    if (this.dom.masterPowerBtn) {
      this.dom.masterPowerBtn.classList.add('active');
      if (this.dom.powerBtnLabel) this.dom.powerBtnLabel.textContent = 'On';
    }

    // Update active highlight in DOM
    document.querySelectorAll('.hw-card').forEach(c => {
      c.classList.toggle('active', parseInt(c.dataset.id) === pid);
    });
    // Scroll active card into view
    const activeEl = document.getElementById(`hwCard_${pid}`);
    if (activeEl && this.dom.hwPatternsGrid) {
      activeEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    if (this.dom.patternJumpInput) {
      this.dom.patternJumpInput.value = pid;
    }
    if (this.dom.activeHwPatternBadge) {
      const name = pat ? pat.name : `Pattern #${pid}`;
      this.dom.activeHwPatternBadge.textContent = `Active: Pattern #${pid} - ${name}`;
    }
  }

  initPatternControls() {
    // Search input
    if (this.dom.effectSearchInput) {
      this.dom.effectSearchInput.addEventListener('input', (e) => {
        this.searchQuery = e.target.value;
        if (this.dom.clearSearchBtn) {
          this.dom.clearSearchBtn.style.display = this.searchQuery ? 'block' : 'none';
        }
        this.renderPatterns();
      });
    }

    if (this.dom.clearSearchBtn) {
      this.dom.clearSearchBtn.addEventListener('click', () => {
        this.searchQuery = '';
        if (this.dom.effectSearchInput) this.dom.effectSearchInput.value = '';
        this.dom.clearSearchBtn.style.display = 'none';
        this.renderPatterns();
      });
    }

    // Category pills
    if (this.dom.effectsCategoryChips) {
      this.dom.effectsCategoryChips.querySelectorAll('.cat-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          this.dom.effectsCategoryChips.querySelectorAll('.cat-chip').forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          this.currentCategory = btn.dataset.category;
          this.renderPatterns();
        });
      });
    }

    // Previous / Next / Jump / Random
    if (this.dom.btnPrevPattern) {
      this.dom.btnPrevPattern.addEventListener('click', () => {
        let prevId = this.currentPatternId - 1;
        if (prevId < 1) prevId = 210;
        this.activateHardwarePattern(prevId);
      });
    }

    if (this.dom.btnNextPattern) {
      this.dom.btnNextPattern.addEventListener('click', () => {
        let nextId = this.currentPatternId + 1;
        if (nextId > 210) nextId = 1;
        this.activateHardwarePattern(nextId);
      });
    }

    if (this.dom.btnRandomPattern) {
      this.dom.btnRandomPattern.addEventListener('click', () => {
        const randId = Math.floor(Math.random() * 210) + 1;
        this.activateHardwarePattern(randId);
      });
    }

    if (this.dom.patternJumpInput) {
      this.dom.patternJumpInput.addEventListener('change', (e) => {
        let val = parseInt(e.target.value);
        if (isNaN(val)) val = 1;
        val = Math.max(1, Math.min(210, val));
        this.activateHardwarePattern(val);
      });
      this.dom.patternJumpInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          let val = parseInt(e.target.value);
          if (isNaN(val)) val = 1;
          val = Math.max(1, Math.min(210, val));
          this.activateHardwarePattern(val);
        }
      });
    }

    // Music Reactive speed toggle
    if (this.dom.hwMusicReactiveToggle) {
      this.dom.hwMusicReactiveToggle.addEventListener('change', (e) => {
        const checked = e.target.checked;
        this.sendAction({ action: 'set_hardware_music_reactive', enabled: checked });
        if (this.dom.hwSpeedModeTag) {
          this.dom.hwSpeedModeTag.textContent = checked ? 'Beat sync' : 'Fixed speed';
        }
      });
    }

    // Hardware Speed Detector Mode Pills (Auto / Beat / Vocal)
    if (this.dom.hwModePillButtons && this.dom.hwModePillButtons.length > 0) {
      this.dom.hwModePillButtons.forEach(btn => {
        btn.addEventListener('click', () => {
          const mode = btn.dataset.mode;
          if (!mode) return;
          this.dom.hwModePillButtons.forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          this.sendAction({ action: 'set_hardware_speed_mode', mode: mode });
        });
      });
    }

    // Base speed slider
    if (this.dom.hwBaseSpeedSlider) {
      this.dom.hwBaseSpeedSlider.addEventListener('input', (e) => {
        const val = parseInt(e.target.value);
        if (this.dom.hwBaseSpeedVal) this.dom.hwBaseSpeedVal.textContent = `${val}%`;
        this.debounceAction({ action: 'set_hardware_speed', speed: val });
      });
    }

    // Global keyboard navigation when in App Effects Tab
    window.addEventListener('keydown', (e) => {
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
      if (this.dom.tabAppEffects?.classList.contains('active')) {
        if (e.key === 'ArrowLeft') {
          e.preventDefault();
          let prevId = this.currentPatternId - 1;
          if (prevId < 1) prevId = 210;
          this.activateHardwarePattern(prevId);
        } else if (e.key === 'ArrowRight') {
          e.preventDefault();
          let nextId = this.currentPatternId + 1;
          if (nextId > 210) nextId = 1;
          this.activateHardwarePattern(nextId);
        }
      }
    });
  }

  /* -------------------------------------------------------------------------
   * WLED 220 Native Hardware Effects Engine
   * ------------------------------------------------------------------------- */
  async fetchWledEffects() {
    try {
      const res = await fetch('/api/wled-effects');
      const data = await res.json();
      // A strip can't show 2D-matrix effects, and reserved slots are empty, so leave them out.
      this.wledEffects = (data.effects || []).filter(fx => !fx.matrix && !fx.reserved);
      const tabCount = document.getElementById('wledTabCount');
      if (tabCount) tabCount.textContent = this.wledEffects.length;
      this.wledPalettes = data.palettes || [];
      this.populateWledPalettes();
      this.updateWledFavCount();
      this.renderWledEffects();
      this.initWledControls();
    } catch (e) {
      console.warn("Could not fetch WLED effects:", e);
    }
  }

  /* Previous / Next walk the shown effects, so they skip the hidden ids. */
  stepWledEffect(dir) {
    const list = this.wledEffects;
    if (!list.length) return;
    const at = list.findIndex(f => f.id === this.currentWledFx);
    const i = at < 0 ? (dir > 0 ? 0 : list.length - 1) : (at + dir + list.length) % list.length;
    this.activateWledEffect(list[i].id);
  }

  populateWledPalettes() {
    this.renderPaletteSelect();
  }

  updateWledFavCount() {
    if (this.dom.wledFavCount) {
      this.dom.wledFavCount.textContent = this.wledFavorites.size;
    }
  }

  toggleWledFavorite(fxId, e) {
    if (e) e.stopPropagation();
    if (this.wledFavorites.has(fxId)) {
      this.wledFavorites.delete(fxId);
    } else {
      this.wledFavorites.add(fxId);
    }
    localStorage.setItem('lumina_wled_favs', JSON.stringify(Array.from(this.wledFavorites)));
    this.updateWledFavCount();

    const btn = document.getElementById(`wledFavBtn_${fxId}`);
    if (btn) {
      btn.classList.toggle('favorited', this.wledFavorites.has(fxId));
    }
    if (this.currentWledCategory === 'favorites') {
      this.renderWledEffects();
    }
  }

  getWledCategory(fx) {
    if (fx.sound) return 'audio';    // WLED's own flag for effects that use sound
    const n = (fx.name || '').toLowerCase();
    if (n.includes('fire') || n.includes('candle') || n.includes('heat') || n.includes('breathe') || n.includes('solid')) return 'fire';
    if (n.includes('chase') || n.includes('run') || n.includes('meteor') || n.includes('scanner') || n.includes('wipe') || n.includes('sweep')) return 'chases';
    if (n.includes('aurora') || n.includes('plasma') || n.includes('wave') || n.includes('ripple') || n.includes('noise') || n.includes('galaxy') || n.includes('matrix')) return 'cosmic';
    return 'classics';
  }

  renderWledEffects() {
    if (!this.dom.wledEffectsGrid) return;
    const grid = this.dom.wledEffectsGrid;
    grid.innerHTML = '';

    const query = this.wledSearchQuery.toLowerCase().trim();
    const category = this.currentWledCategory;

    const filtered = this.wledEffects.filter(fx => {
      // Category filter
      if (category === 'favorites') {
        if (!this.wledFavorites.has(fx.id)) return false;
      } else if (category !== 'all') {
        const cat = this.getWledCategory(fx);
        if (cat !== category) return false;
      }

      // Search filter
      if (query) {
        const idMatch = `#${fx.id}`.includes(query) || `${fx.id}` === query;
        const nameMatch = (fx.name || '').toLowerCase().includes(query);
        if (!idMatch && !nameMatch) return false;
      }
      return true;
    });

    if (this.dom.wledCountLabel) {
      this.dom.wledCountLabel.textContent = `Showing ${filtered.length} of ${this.wledEffects.length} effects`;
    }

    if (filtered.length === 0) {
      const emptyMsg = document.createElement('div');
      emptyMsg.className = 'empty-patterns-msg';
      emptyMsg.textContent = `No effects match "${this.wledSearchQuery}"`;
      grid.appendChild(emptyMsg);
      return;
    }

    filtered.forEach(fx => {
      const card = document.createElement('div');
      // Only while a native effect runs: currentWledFx starts at 0 and outlives the effect.
      const isActive = this.telemetry?.wled_native_fx != null && this.telemetry.wled_native_fx === fx.id;
      card.className = `hw-card ${isActive ? 'active' : ''}`;
      this.makeSelectable(card);
      card.id = `wledCard_${fx.id}`;
      card.dataset.id = fx.id;

      const isFav = this.wledFavorites.has(fx.id);
      const cat = this.getWledCategory(fx);

      card.innerHTML = `
        <div class="hw-card-top">
          <span class="hw-pid-badge">#${fx.id}</span>
          <span class="hw-dir-badge">WLED</span>
          <button class="hw-fav-btn ${isFav ? 'favorited' : ''}" id="wledFavBtn_${fx.id}" title="${isFav ? 'Remove from favorites' : 'Add to favorites'}"><svg viewBox="0 0 24 24"><polygon points="12 3 14.8 8.9 21 9.8 16.5 14.2 17.6 20.5 12 17.5 6.4 20.5 7.5 14.2 3 9.8 9.2 8.9"></polygon></svg></button>
        </div>
        <div class="hw-card-title">${fx.name}</div>
        <div class="hw-card-bottom">
          <span class="hw-cat-tag">${cat.charAt(0).toUpperCase() + cat.slice(1)}</span>
        </div>
      `;

      card.querySelector('.hw-fav-btn').addEventListener('click', (e) => {
        this.toggleWledFavorite(fx.id, e);
      });

      card.addEventListener('click', () => {
        this.activateWledEffect(fx.id);
      });

      grid.appendChild(card);
    });
  }

  activateWledEffect(fxId) {
    this.currentWledFx = fxId;
    const fx = this.wledEffects.find(f => f.id === fxId);
    const fxName = fx ? fx.name : `Effect #${fxId}`;
    const speed = parseInt(this.dom.wledSpeedSlider?.value || 128);
    const intensity = parseInt(this.dom.wledIntensitySlider?.value || 128);
    const palette = this.wledPal ?? 0;

    this.sendAction({
      action: 'set_wled_effect',
      fx: fxId,
      name: fxName,
      speed: speed,
      intensity: intensity,
      palette: palette,
    });

    if (this.dom.masterPowerBtn) {
      this.dom.masterPowerBtn.classList.add('active');
      if (this.dom.powerBtnLabel) this.dom.powerBtnLabel.textContent = 'On';
    }

    // Highlight card
    document.querySelectorAll('#wledEffectsGrid .hw-card').forEach(c => {
      c.classList.toggle('active', parseInt(c.dataset.id) === fxId);
    });

    const activeEl = document.getElementById(`wledCard_${fxId}`);
    if (activeEl && this.dom.wledEffectsGrid) {
      activeEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    if (this.dom.wledJumpInput) {
      this.dom.wledJumpInput.value = fxId;
    }
    if (this.dom.activeWledBadge) {
      this.dom.activeWledBadge.textContent = `Active: #${fxId} ${fxName}`;
    }
  }

  initWledControls() {
    // Search input
    if (this.dom.wledSearchInput) {
      this.dom.wledSearchInput.addEventListener('input', (e) => {
        this.wledSearchQuery = e.target.value;
        if (this.dom.clearWledSearchBtn) {
          this.dom.clearWledSearchBtn.style.display = this.wledSearchQuery ? 'block' : 'none';
        }
        this.renderWledEffects();
      });
    }

    if (this.dom.clearWledSearchBtn) {
      this.dom.clearWledSearchBtn.addEventListener('click', () => {
        if (this.dom.wledSearchInput) this.dom.wledSearchInput.value = '';
        this.wledSearchQuery = '';
        this.dom.clearWledSearchBtn.style.display = 'none';
        this.renderWledEffects();
      });
    }

    // Jump Input
    if (this.dom.wledJumpInput) {
      this.dom.wledJumpInput.addEventListener('change', (e) => {
        let val = parseInt(e.target.value);
        if (isNaN(val)) val = 0;
        // Numbers are WLED's own ids; a hidden one lands on the next shown effect.
        const fx = this.wledEffects.find(f => f.id >= val) || this.wledEffects[this.wledEffects.length - 1];
        if (fx) {
          e.target.value = fx.id;
          this.activateWledEffect(fx.id);
        }
      });
    }

    // Prev / Next
    if (this.dom.btnPrevWled) {
      this.dom.btnPrevWled.addEventListener('click', () => {
        this.stepWledEffect(-1);
      });
    }

    if (this.dom.btnNextWled) {
      this.dom.btnNextWled.addEventListener('click', () => {
        this.stepWledEffect(1);
      });
    }

    // Surprise Me
    if (this.dom.btnRandomWled) {
      this.dom.btnRandomWled.addEventListener('click', () => {
        if (this.wledEffects.length > 0) {
          const rand = Math.floor(Math.random() * this.wledEffects.length);
          this.activateWledEffect(this.wledEffects[rand].id);
        }
      });
    }

    // Category filter chips
    if (this.dom.wledCategoryChips) {
      this.dom.wledCategoryChips.querySelectorAll('.cat-chip').forEach(btn => {
        btn.addEventListener('click', () => {
          this.dom.wledCategoryChips.querySelectorAll('.cat-chip').forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          this.currentWledCategory = btn.dataset.category;
          this.renderWledEffects();
        });
      });
    }

    // Speed Slider
    if (this.dom.wledSpeedSlider) {
      this.dom.wledSpeedSlider.addEventListener('input', (e) => {
        const val = parseInt(e.target.value);
        if (this.dom.wledSpeedVal) {
          const pct = Math.round((val / 255) * 100);
          this.dom.wledSpeedVal.textContent = `${val} (${pct}%)`;
        }
        this.sendAction({ action: 'set_wled_speed', value: val });
      });
    }

    // Intensity Slider
    if (this.dom.wledIntensitySlider) {
      this.dom.wledIntensitySlider.addEventListener('input', (e) => {
        const val = parseInt(e.target.value);
        if (this.dom.wledIntensityVal) {
          const pct = Math.round((val / 255) * 100);
          this.dom.wledIntensityVal.textContent = `${val} (${pct}%)`;
        }
        this.sendAction({ action: 'set_wled_intensity', value: val });
      });
    }

  }

  showToast(message) {
    const container = this.dom.toastContainer || document.getElementById('toastContainer');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.innerHTML = '<span class="toast-led"></span>';
    toast.append(message);
    container.appendChild(toast);
    setTimeout(() => {
      toast.classList.add('toast-hide');
      setTimeout(() => toast.remove(), 350);
    }, 2800);
  }

  /* -------------------------------------------------------------------------
   * Interactive Event Listeners & Hardware Controllers
   * ------------------------------------------------------------------------- */
  initEventListeners() {
    // Mode selection (Music + Ambient cards)
    document.querySelectorAll('.mode-card').forEach(card => {
      card.addEventListener('click', () => {
        const mode = card.dataset.mode;
        if (this.dom.masterPowerBtn) {
          this.dom.masterPowerBtn.classList.add('active');
          if (this.dom.powerBtnLabel) this.dom.powerBtnLabel.textContent = 'On';
        }
        const title = card.querySelector('.mode-title')?.textContent || mode;
        this.showToast(title);
        this.sendAction({ action: 'set_mode', mode: mode });
      });
    });

    // Master Power Toggle
    this.dom.masterPowerBtn.addEventListener('click', () => {
      const willPower = !this.dom.masterPowerBtn.classList.contains('active');
      if (willPower) {
        this.dom.masterPowerBtn.classList.add('active');
        this.dom.powerBtnLabel.textContent = 'On';
        this.showToast('Power on');
      } else {
        this.dom.masterPowerBtn.classList.remove('active');
        this.dom.powerBtnLabel.textContent = 'Off';
        this.showToast('Power off');
      }
      this.sendAction({ action: 'set_power', power: willPower });
    });

    // Manual Wake & Re-sync Strip Button (Re-syncs after turning off with physical remote)
    // WLED badge doubles as a Reconnect button: probe now, then report from telemetry.
    if (this.dom.bleBadge) {
      const badge = this.dom.bleBadge;
      badge.setAttribute('role', 'button');
      badge.tabIndex = 0;
      badge.style.cursor = 'pointer';
      badge.setAttribute('aria-label', 'Reconnect to WLED');
      const reconnect = () => {
        this.reconnectSince = Date.now();
        this.showToast('Searching for WLED...');
        this.sendAction({ action: 'reconnect_wled' });
      };
      badge.addEventListener('click', reconnect);
      badge.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); reconnect(); }
      });
    }

    // Tuning: manual WLED IP. The backend saves it to config.json and reconnects.
    const ipForm = document.getElementById('wledIpForm');
    const ipInput = document.getElementById('wledIpInput');
    if (ipForm && ipInput) {
      ipForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const ip = ipInput.value.trim();
        const parts = ip.split('.');
        if (parts.length !== 4 || !parts.every(p => /^\d{1,3}$/.test(p) && +p <= 255)) {
          this.showToast('Enter an IPv4 address like 192.168.1.100');
          ipInput.focus();
          return;
        }
        this.sendAction({ action: 'set_wled_host', host: ip });
        if (this.dom.bleLabel) this.dom.bleLabel.textContent = `WLED ${ip}`;
        this.reconnectSince = Date.now();
        this.showToast(`Connecting to WLED ${ip}...`);
      });
    }

    if (this.dom.wakeStripBtn) {
      this.dom.wakeStripBtn.addEventListener('click', () => {
        this.dom.wakeStripBtn.classList.add('pulsing');
        if (this.dom.wakeBtnLabel) this.dom.wakeBtnLabel.textContent = 'Waking';
        if (this.dom.masterPowerBtn) {
          this.dom.masterPowerBtn.classList.add('active');
          if (this.dom.powerBtnLabel) this.dom.powerBtnLabel.textContent = 'On';
        }
        this.showToast('Strip woken');
        this.sendAction({ action: 'wake_strip' });
        setTimeout(() => {
          this.dom.wakeStripBtn.classList.remove('pulsing');
          if (this.dom.wakeBtnLabel) this.dom.wakeBtnLabel.textContent = 'Awake';
          setTimeout(() => {
            if (this.dom.wakeBtnLabel) this.dom.wakeBtnLabel.textContent = 'Wake';
          }, 1500);
        }, 600);
      });
    }

    // Fallback handler for album art error
    if (this.dom.albumArtImg) {
      this.dom.albumArtImg.addEventListener('error', () => {
        if (!this.dom.albumArtImg.src.includes('fallback=1')) {
          this.dom.albumArtImg.src = `/api/album-art?fallback=1&t=${Date.now()}`;
        }
      });
    }

    // Synchronized Master Brightness Control
    const syncBrightness = (val) => {
      val = parseInt(val);
      if (isNaN(val)) val = 100;
      val = Math.min(100, Math.max(0, val));

      if (this.dom.brightnessSlider) this.dom.brightnessSlider.value = val;
      if (this.dom.brightnessValText) this.dom.brightnessValText.textContent = `${val}%`;
      if (this.dom.headerBrightnessSlider) this.dom.headerBrightnessSlider.value = val;
      if (this.dom.headerBrightnessVal) this.dom.headerBrightnessVal.textContent = `${val}%`;
      if (this.dom.dockBrightnessSlider) this.dom.dockBrightnessSlider.value = val;
      if (this.dom.dockBrightnessVal) this.dom.dockBrightnessVal.textContent = `${val}%`;
      if (this.dom.theaterBrightnessSlider) this.dom.theaterBrightnessSlider.value = val;
      if (this.dom.theaterBrightnessVal) this.dom.theaterBrightnessVal.textContent = `${val}%`;

      document.querySelectorAll('.bright-tick').forEach(tick => {
        tick.classList.toggle('active', parseInt(tick.dataset.val) === val);
      });

      this.debounceAction({ action: 'set_brightness', value: val });
    };

    [this.dom.brightnessSlider, this.dom.headerBrightnessSlider, this.dom.dockBrightnessSlider, this.dom.theaterBrightnessSlider].forEach(slider => {
      slider?.addEventListener('input', (e) => syncBrightness(e.target.value));
    });

    document.querySelectorAll('.bright-tick').forEach(tick => {
      tick.addEventListener('click', () => {
        const val = parseInt(tick.dataset.val);
        syncBrightness(val);
        this.showToast(`Brightness set to ${val}%`);
      });
    });

    // Synchronized Sensitivity Slider
    const syncSensitivity = (val) => {
      val = parseFloat(val);
      const ratio = (val / 100.0).toFixed(2);
      if (this.dom.sensitivitySlider) this.dom.sensitivitySlider.value = val;
      if (this.dom.sensitivityValText) this.dom.sensitivityValText.textContent = `${ratio}x`;
      if (this.dom.dockSensitivitySlider) this.dom.dockSensitivitySlider.value = val;
      if (this.dom.dockSensitivityVal) this.dom.dockSensitivityVal.textContent = `${ratio}x`;
      this.debounceAction({ action: 'set_sensitivity', value: parseFloat(ratio) });
    };

    [this.dom.sensitivitySlider, this.dom.dockSensitivitySlider].forEach(slider => {
      slider?.addEventListener('input', (e) => syncSensitivity(e.target.value));
    });

    // Synchronized Speed Slider
    const syncSpeed = (val) => {
      val = parseFloat(val);
      const ratio = (val / 100.0).toFixed(2);
      if (this.dom.speedSlider) this.dom.speedSlider.value = val;
      if (this.dom.speedValText) this.dom.speedValText.textContent = `${ratio}x`;
      if (this.dom.dockSpeedSlider) this.dom.dockSpeedSlider.value = val;
      if (this.dom.dockSpeedVal) this.dom.dockSpeedVal.textContent = `${ratio}x`;
      this.debounceAction({ action: 'set_speed', value: parseFloat(ratio) });
    };

    [this.dom.speedSlider, this.dom.dockSpeedSlider].forEach(slider => {
      slider?.addEventListener('input', (e) => syncSpeed(e.target.value));
    });

    // Light Fluidity & Smoothness Slider
    if (this.dom.smoothnessSlider) {
      this.dom.smoothnessSlider.addEventListener('input', (e) => {
        const val = parseFloat(e.target.value) / 100.0;
        let desc = "Balanced";
        if (val < 0.7) desc = "Snappy";
        else if (val > 1.8) desc = "Ultra Fluid";
        else if (val > 1.2) desc = "Silky Smooth";
        this.dom.smoothnessValText.textContent = `${val.toFixed(2)}x (${desc})`;
        this.debounceAction({ action: 'set_smoothness', value: val });
      });
    }

    // Drop Strobe Toggle
    this.dom.dropStrobeToggle?.addEventListener('change', (e) => {
      this.sendAction({ action: 'set_drop_strobe', enabled: e.target.checked });
      this.showToast(e.target.checked ? 'Flash on drops on' : 'Flash on drops off');
    });

    // Idle Standby Breathe Toggle
    this.dom.idleBreatheToggle?.addEventListener('change', (e) => {
      this.sendAction({ action: 'set_idle', behavior: e.target.checked ? 'breathe' : 'off' });
      this.showToast(e.target.checked ? 'Glow when idle on' : 'Glow when idle off');
    });

    // Strip direction (config.reverse_direction): the stream loop flips the outgoing frame; the
    // preview is mirrored so pulses on screen travel the same way as on the real strip.
    // Shared by the Tuning toggle and the Flip button in the strip header.
    const revToggle = document.getElementById('reverseDirectionToggle');
    const revHint = document.getElementById('reverseDirectionHint');
    const flipBtn = document.getElementById('flipOrientationBtn');
    const applyReverse = (on, persist) => {
      this.reverseDirection = on;
      const label = on ? 'Right-to-Left' : 'Left-to-Right';
      if (revToggle) revToggle.checked = on;
      if (revHint) revHint.textContent = label;
      if (flipBtn) {
        flipBtn.textContent = `⇄ ${label}`;
        flipBtn.setAttribute('aria-pressed', String(on));
      }
      document.querySelector('#ledStripCard .strip-scale')?.classList.toggle('reversed', on);
      this.drawStrip(this.dom.virtualLedStrip);
      if (this.dom.theaterOverlay?.classList.contains('active')) this.drawStrip(this.dom.theaterStrip);
      if (!persist) return;
      fetch('/api/config', { method: 'POST', headers: { 'Content-Type': 'application/json',
          ...(new URLSearchParams(location.search).get('token') ? { Authorization: 'Bearer ' + new URLSearchParams(location.search).get('token') } : {}) },
        body: JSON.stringify({ reverse_direction: on }) }).catch(() => {});
      this.showToast(`Strip direction: ${label}`);
    };
    fetch('/api/config').then(r => r.json()).then(c => applyReverse(!!c.reverse_direction, false)).catch(() => {});
    revToggle?.addEventListener('change', (e) => applyReverse(e.target.checked, true));
    flipBtn?.addEventListener('click', () => applyReverse(!this.reverseDirection, true));

    this.initColorStudio();

    // Strip Color Order Calibration Pills
    if (this.dom.colorOrderPills) {
      this.dom.colorOrderPills.querySelectorAll('.order-pill').forEach(btn => {
        btn.addEventListener('click', () => {
          const order = btn.dataset.order;
          this.sendAction({ action: 'set_color_order', order: order });
          this.dom.colorOrderPills.querySelectorAll('.order-pill').forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          if (this.dom.currentColorOrderBadge) {
            this.dom.currentColorOrderBadge.textContent = `${order.toUpperCase()} (Active)`;
          }
          this.showToast(`Color order ${order.toUpperCase()}`);
        });
      });
    }

    // Diagnostic Pure Color Swatch Buttons
    document.querySelectorAll('.test-swatch-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const color = btn.dataset.color;
        if (this.dom.masterPowerBtn) {
          this.dom.masterPowerBtn.classList.add('active');
          if (this.dom.powerBtnLabel) this.dom.powerBtnLabel.textContent = 'On';
        }
        this.sendAction({ action: 'test_color', color: color });
        btn.classList.add('active-hit');
        this.showToast(`Showing ${color}`);
        setTimeout(() => btn.classList.remove('active-hit'), 800);
      });
    });

    // Click to copy RGB / Hex
    this.dom.copyRgbBtn?.addEventListener('click', () => {
      const text = this.dom.liveRgbLabel?.textContent || '';
      navigator.clipboard?.writeText(text).then(() => {
        this.showToast(`Copied ${text}`);
      });
    });

    this.dom.copyHexBadge?.addEventListener('click', () => {
      const hex = this.dom.colorHexText?.textContent || '';
      navigator.clipboard?.writeText(hex).then(() => {
        this.showToast(`Copied ${hex}`);
      });
    });

    // Persistent Quick Dock Collapse Toggle
    this.dom.toggleDockCollapseBtn?.addEventListener('click', () => {
      this.dom.persistentQuickDock?.classList.toggle('dock-collapsed');
    });

    // Theater Mode Handlers
    const toggleTheater = (open) => {
      const shouldOpen = open !== undefined ? open : !this.dom.theaterOverlay?.classList.contains('active');
      if (shouldOpen) {
        this.dom.theaterOverlay?.classList.add('active');
        this.initTheaterStrip();
      } else {
        this.dom.theaterOverlay?.classList.remove('active');
      }
    };

    this.dom.btnTheaterMode?.addEventListener('click', () => toggleTheater(true));
    this.dom.exitTheaterBtn?.addEventListener('click', () => toggleTheater(false));

    // Shortcuts Modal Handlers
    const toggleShortcuts = (open) => {
      const shouldOpen = open !== undefined ? open : !this.dom.shortcutsModal?.classList.contains('active');
      this.dom.shortcutsModal?.classList.toggle('active', shouldOpen);
    };

    this.dom.btnOpenShortcuts?.addEventListener('click', () => toggleShortcuts(true));
    this.dom.closeShortcutsBtn?.addEventListener('click', () => toggleShortcuts(false));
    this.dom.shortcutsModal?.addEventListener('click', (e) => {
      if (e.target === this.dom.shortcutsModal) toggleShortcuts(false);
    });

    // Global Keyboard Shortcuts
    window.addEventListener('keydown', (e) => {
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') {
        if (e.key === 'Escape') {
          e.target.blur();
        }
        return;
      }

      if (e.key === ' ') {
        if (e.target !== document.body) return;   // Space belongs to the focused control
        e.preventDefault();
        this.dom.masterPowerBtn?.click();
      } else if (e.key === 'f' || e.key === 'F') {
        e.preventDefault();
        toggleTheater();
      } else if (e.key === '?' || e.key === '/') {
        if (e.key === '?') {
          e.preventDefault();
          toggleShortcuts();
        } else if (e.key === '/') {
          e.preventDefault();
          this.dom.tabAppEffects?.click();
          this.dom.effectSearchInput?.focus();
        }
      } else if (e.key === 'Escape') {
        toggleTheater(false);
        toggleShortcuts(false);
      } else if (e.key === 'w' || e.key === 'W') {
        this.dom.wakeStripBtn?.click();
      } else if (e.key === 'r' || e.key === 'R') {
        this.dom.btnRandomPattern?.click();
      } else if (e.key >= '1' && e.key <= '5') {
        const tabList = [
          this.dom.tabAppEffects,
          this.dom.tabCustom,
          this.dom.tabWledEffects,
          this.dom.tabColors,
          this.dom.tabDynamics
        ];
        const idx = parseInt(e.key) - 1;
        if (tabList[idx]) tabList[idx].click();
      }
    });
  }


  debounceAction(payload, delay = 60) {
    clearTimeout(this.sliderDebounce);
    this.sliderDebounce = setTimeout(() => {
      this.sendAction(payload);
    }, delay);
  }

  /* -------------------------------------------------------------------------
   * Colors tab: HSV wheel, hex, RGB sliders, calibrated whites, swatches
   * ------------------------------------------------------------------------- */
  static kelvinToRgb(kelvin) {
    const t = Math.min(Math.max(kelvin, 1000), 40000) / 100;
    let r, g, b;
    if (t <= 66) { r = 255; g = 99.4708025861 * Math.log(t) - 161.1195681661; }
    else { r = 329.698727446 * Math.pow(t - 60, -0.1332047592); g = 288.1221695283 * Math.pow(t - 60, -0.0755148492); }
    if (t >= 66) b = 255; else if (t <= 19) b = 0; else b = 138.5177312231 * Math.log(t - 10) - 305.0447927307;
    const c = (v) => Math.round(Math.min(255, Math.max(0, v)));
    return [c(r), c(g), c(b)];
  }

  static hsvToRgb(h, s, v) {
    const f = (n) => { const k = (n + h / 60) % 6; return v - v * s * Math.max(0, Math.min(k, 4 - k, 1)); };
    return [f(5), f(3), f(1)].map(x => Math.round(x * 255));
  }

  static rgbToHsv(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    let h = 0;
    if (d) {
      if (mx === r) h = ((g - b) / d + 6) % 6; else if (mx === g) h = (b - r) / d + 2; else h = (r - g) / d + 4;
      h *= 60;
    }
    return { h, s: mx ? d / mx : 0, v: mx };
  }

  initColorStudio() {
    const COLOR_SEND_MS = 50;
    const d = this.dom;
    if (!d.hsvWheel) return;
    const hsv = { h: 0, s: 1, v: 1 };
    this.colorState = { rgb: [255, 30, 80], dragging: false };
    // The studio is "locally owned" while a control is held or used, and until the server has
    // caught up with what we sent; telemetry frames in that window must not repaint it.
    const OWN_MS = 300, SERVER_WAIT_MS = 1000;
    const own = { held: false, lastLocal: 0, sentKey: null, sentAt: 0 };
    this.colorOwn = own;
    const touch = () => { own.lastLocal = performance.now(); };
    let lastSend = 0, pendingTimer = null;

    const hex2 = (n) => n.toString(16).padStart(2, '0');
    const toHex = (rgb) => '#' + rgb.map(hex2).join('').toUpperCase();
    const parseHex = (text) => {
      const m = /^#?([0-9a-fA-F]{6})$/.exec(String(text).trim());
      if (!m) return null;
      return [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16));
    };

    const drawWheel = () => {
      const cv = d.hsvWheel, ctx = cv.getContext('2d');
      const w = cv.width, c = w / 2, R = c - 6;
      if (!this.wheelBase) {
        const base = document.createElement('canvas');
        base.width = base.height = w;
        const bctx = base.getContext('2d');
        const img = bctx.createImageData(w, w);
        for (let y = 0; y < w; y++) for (let x = 0; x < w; x++) {
          const dx = x + 0.5 - c, dy = y + 0.5 - c, r = Math.hypot(dx, dy);
          if (r > R) continue;
          const hue = (Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360;
          const [rr, gg, bb] = LuminaStation.hsvToRgb(hue, r / R, 1);
          const i = (y * w + x) * 4;
          img.data[i] = rr; img.data[i + 1] = gg; img.data[i + 2] = bb; img.data[i + 3] = 255;
        }
        bctx.putImageData(img, 0, 0);
        this.wheelBase = base;
      }
      ctx.clearRect(0, 0, w, w);
      ctx.drawImage(this.wheelBase, 0, 0);
      ctx.fillStyle = `rgba(15,15,16,${1 - hsv.v})`;      // value darkens the disc
      ctx.beginPath(); ctx.arc(c, c, R, 0, Math.PI * 2); ctx.fill();
      const ang = hsv.h * Math.PI / 180, px = c + Math.cos(ang) * hsv.s * R, py = c + Math.sin(ang) * hsv.s * R;
      ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.beginPath(); ctx.arc(px, py, 8, 0, Math.PI * 2); ctx.stroke();
      ctx.lineWidth = 1; ctx.strokeStyle = 'rgba(0,0,0,0.6)'; ctx.beginPath(); ctx.arc(px, py, 9.5, 0, Math.PI * 2); ctx.stroke();
    };

    // Paint every control from `rgb` without sending anything.
    const paint = (rgb, { keepHsv = false, keepHexText = false } = {}) => {
      const same = this.colorState.rgb.join(',') === rgb.join(',');
      this.colorState.rgb = rgb.slice();
      if (!keepHsv && !same) {
        const n = LuminaStation.rgbToHsv(...rgb);
        // A grey or black has no hue of its own: keep the one the user last had.
        if (n.s > 0 && n.v > 0) hsv.h = n.h;
        if (n.v > 0) hsv.s = n.s;
        hsv.v = n.v;
      }
      const hex = toHex(rgb);
      d.rgbR.value = rgb[0]; d.rgbG.value = rgb[1]; d.rgbB.value = rgb[2];
      ['R', 'G', 'B'].forEach((k, i) => { const el = document.getElementById('rgb' + k + 'Val'); if (el) el.textContent = rgb[i]; });
      d.hsvValue.value = Math.round(hsv.v * 100);
      if (!keepHexText && document.activeElement !== d.hexInput) { d.hexInput.value = hex; d.hexInput.removeAttribute('aria-invalid'); }
      if (d.colorHexText) d.colorHexText.textContent = hex;
      if (d.colorPreviewDot) d.colorPreviewDot.style.background = hex;
      d.hsvWheel.setAttribute('aria-valuenow', String(Math.round(hsv.h)));
      d.hsvWheel.setAttribute('aria-valuetext', `Hue ${Math.round(hsv.h)} degrees, saturation ${Math.round(hsv.s * 100)} percent`);
      drawWheel();
    };
    // Telemetry path: repaint only, never send.
    this.paintColorStudio = (rgb) => {
      const now = performance.now();
      if (this.colorState.dragging || own.held || now - own.lastLocal < OWN_MS) return;
      if (own.sentKey) {
        if (rgb.join(',') !== own.sentKey && now - own.sentAt < SERVER_WAIT_MS) return;
        own.sentKey = null;
      }
      if (rgb.join(',') === this.colorState.rgb.join(',')) return;
      paint(rgb);   // an unchanged colour keeps the float HSV (no round trip through rounded RGB)
    };

    const flush = () => {
      pendingTimer = null;
      lastSend = performance.now();
      own.sentKey = this.colorState.rgb.join(','); own.sentAt = lastSend; touch();
      this.sendAction({ action: 'set_custom_color', color: this.colorState.rgb.slice() });
    };
    // At most one message per COLOR_SEND_MS while dragging; `final` sends immediately on release.
    const send = (final = false) => {
      this.markPowerOn();
      const wait = COLOR_SEND_MS - (performance.now() - lastSend);
      if (final || wait <= 0) { if (pendingTimer) clearTimeout(pendingTimer); pendingTimer = null; flush(); }
      else if (!pendingTimer) pendingTimer = setTimeout(flush, wait);
    };
    const applyRgb = (rgb, opts, final = true) => { paint(rgb, opts); send(final); };
    const applyHsv = (final) => {
      applyRgb(LuminaStation.hsvToRgb(hsv.h, hsv.s, hsv.v), { keepHsv: true }, final);
    };

    // Any use of a colour control owns the studio until released.
    const studio = document.querySelector('.color-studio') || d.hsvWheel.parentElement;
    studio.addEventListener('pointerdown', () => { own.held = true; touch(); });
    studio.addEventListener('input', touch);
    studio.addEventListener('keydown', touch);
    const release = () => { own.held = false; touch(); };
    document.addEventListener('pointerup', release);
    document.addEventListener('pointercancel', release);
    studio.addEventListener('change', release);

    // Wheel: pointer drag
    const fromPointer = (e) => {
      const r = d.hsvWheel.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width * 2 - 1, y = (e.clientY - r.top) / r.height * 2 - 1;
      const k = (d.hsvWheel.width / 2 - 6) / (d.hsvWheel.width / 2);
      hsv.h = (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
      hsv.s = Math.min(1, Math.hypot(x, y) / k);
    };
    d.hsvWheel.addEventListener('pointerdown', (e) => {
      this.colorState.dragging = true;
      d.hsvWheel.setPointerCapture?.(e.pointerId);
      fromPointer(e); applyHsv(false);
    });
    d.hsvWheel.addEventListener('pointermove', (e) => {
      if (!this.colorState.dragging) return;
      fromPointer(e); applyHsv(false);
    });
    d.hsvWheel.addEventListener('pointerup', (e) => {
      if (!this.colorState.dragging) return;
      fromPointer(e); applyHsv(true);
      this.colorState.dragging = false;
    });
    d.hsvWheel.addEventListener('pointercancel', () => { this.colorState.dragging = false; });

    // Wheel: keyboard (hue +-5 degrees, saturation +-5 %)
    d.hsvWheel.addEventListener('keydown', (e) => {
      const step = { ArrowLeft: ['h', -5], ArrowRight: ['h', 5], ArrowUp: ['s', 0.05], ArrowDown: ['s', -0.05] }[e.key];
      if (!step) return;
      e.preventDefault();
      if (step[0] === 'h') hsv.h = (hsv.h + step[1] + 360) % 360;
      else hsv.s = Math.min(1, Math.max(0, Math.round((hsv.s + step[1]) * 100) / 100));
      applyHsv(false);
    });
    d.hsvWheel.addEventListener('keyup', (e) => { if (e.key.startsWith('Arrow')) send(true); });

    // Value slider
    const onValue = (final) => { hsv.v = Number(d.hsvValue.value) / 100; applyHsv(final); };
    d.hsvValue.addEventListener('input', () => onValue(false));
    d.hsvValue.addEventListener('change', () => onValue(true));

    // RGB sliders
    const onRgb = (final) => applyRgb([d.rgbR, d.rgbG, d.rgbB].map(el => Number(el.value)), {}, final);
    [d.rgbR, d.rgbG, d.rgbB].forEach(el => {
      el.addEventListener('input', () => onRgb(false));
      el.addEventListener('change', () => onRgb(true));
    });

    // Hex input: valid text applies, anything else is flagged and ignored
    d.hexInput.addEventListener('input', () => {
      const rgb = parseHex(d.hexInput.value);
      if (!rgb) { d.hexInput.setAttribute('aria-invalid', 'true'); return; }
      d.hexInput.removeAttribute('aria-invalid');
      applyRgb(rgb, { keepHexText: true });
    });
    d.hexInput.addEventListener('blur', () => {
      d.hexInput.value = toHex(this.colorState.rgb);
      d.hexInput.removeAttribute('aria-invalid');
    });

    // Swatches and calibrated whites
    document.querySelectorAll('.swatch-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const rgb = parseHex(btn.dataset.hex);
        if (!rgb) return;
        this.showToast(`Set color: ${btn.getAttribute('aria-label') || btn.dataset.hex}`);
        applyRgb(rgb, {});
      });
    });
    document.querySelectorAll('.cct-btn').forEach(btn => {
      const k = Number(btn.dataset.kelvin);
      const dot = btn.querySelector('.white-dot');
      if (dot) dot.style.background = `rgb(${LuminaStation.kelvinToRgb(k).join(',')})`;
      btn.addEventListener('click', () => {
        this.markPowerOn();
        const white = LuminaStation.kelvinToRgb(k);
        own.sentKey = white.join(','); own.sentAt = performance.now(); touch();
        paint(white);
        this.showToast(`White temperature: ${k}K`);
        this.sendAction({ action: 'set_cct', kelvin: k });
      });
    });

    d.copyHexBadge?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); d.copyHexBadge.click(); }
    });
    Object.assign(hsv, LuminaStation.rgbToHsv(...this.colorState.rgb));
    paint(this.colorState.rgb);
  }

  markPowerOn() {
    if (this.dom.masterPowerBtn) {
      this.dom.masterPowerBtn.classList.add('active');
      if (this.dom.powerBtnLabel) this.dom.powerBtnLabel.textContent = 'On';
    }
  }

  sendAction(payload) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  /* -------------------------------------------------------------------------
   * WebSocket Connection & Telemetry Handler
   * ------------------------------------------------------------------------- */
  connectWebSocket() {
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const token = new URLSearchParams(location.search).get('token');
    const wsUrl = `${protocol}//${location.host}/ws${token ? '?token=' + encodeURIComponent(token) : ''}`;

    this.ws = new WebSocket(wsUrl);
    if (!this.visibilityHooked) {
      this.visibilityHooked = true;
      document.addEventListener('visibilitychange', () => this.sendVisibility());
    }

    this.ws.onopen = () => {
      console.log('Connected to LUMINA telemetry');
      this.connected = true;
      this.sendVisibility();
    };

    this.ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (data.type === "preset_saved") {
          console.log(`Track preset saved: ${data.artist} - ${data.title}`);
          return;
        }
        // The rarely-changing fields arrive only when they change: keep the last full state.
        this.telemetryState = Object.assign({}, this.telemetryState, data);
        this.handleTelemetry(this.telemetryState);
      } catch (e) {
        console.error("Telemetry parse error:", e);
      }
    };

    this.ws.onclose = () => {
      this.connected = false;
      this.dom.bleBadge.className = 'status-badge ble-disconnected';
      this.dom.bleLabel.textContent = 'Server Reconnecting...';
      setTimeout(() => this.connectWebSocket(), 2000);
    };
  }

  /* A hidden panel asks the server for 1 Hz telemetry and drops no state. */
  sendVisibility() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ action: 'visibility', visible: !document.hidden && !this.hostHidden }));
    }
  }

  /* -------------------------------------------------------------------------
   * Telemetry Dispatcher (30 FPS)
   * ------------------------------------------------------------------------- */
  handleTelemetry(data) {
    this.telemetry = data;
    this.updateStripFrame(data);

    // Sync WLED live peek client during native effects
    if (this.wledPeekSync) {
      if (data.target_host) this.wledPeekSync.setHost(data.target_host);
      if (data.wled_native_fx !== null && data.wled_native_fx !== undefined && data.power) {
        this.wledPeekSync.start();
      } else {
        this.wledPeekSync.stop();
      }
    }

    // 1. Dynamic Hardware RGB & CSS Variables
    const [r, g, b] = data.rgb;
    document.documentElement.style.setProperty('--live-r', r);
    document.documentElement.style.setProperty('--live-g', g);
    document.documentElement.style.setProperty('--live-b', b);
    document.documentElement.style.setProperty('--live-rgb', `${r}, ${g}, ${b}`);

    // Dual-Zone Dynamic Multi-Segment Rendering
    if (data.dual_mode && data.z1_rgb && data.z2_rgb) {
      const [z1r, z1g, z1b] = data.z1_rgb;
      const [z2r, z2g, z2b] = data.z2_rgb;
      document.documentElement.style.setProperty('--live-rgb-z1', `${z1r}, ${z1g}, ${z1b}`);
      document.documentElement.style.setProperty('--live-rgb-z2', `${z2r}, ${z2g}, ${z2b}`);
      this.dom.virtualLedStrip.classList.add('dual-active');
      if (this.dom.stripFloorGlow) this.dom.stripFloorGlow.classList.add('dual-active');
      if (this.dom.dualZoneHud) this.dom.dualZoneHud.classList.add('active');

      if (this.dom.zone1MeterFill) {
        this.dom.zone1MeterFill.style.width = `${Math.min(100, Math.round((data.z1_level || 0) * 100))}%`;
      }
      if (this.dom.zone2MeterFill) {
        this.dom.zone2MeterFill.style.width = `${Math.min(100, Math.round((data.z2_level || 0) * 100))}%`;
      }

      if (data.dual_type === 'pingpong') {
        if (this.dom.zoneModeTag) this.dom.zoneModeTag.textContent = 'Alternating';
        if (this.dom.zone1Desc) this.dom.zone1Desc.textContent = 'Beat 1';
        if (this.dom.zone2Desc) this.dom.zone2Desc.textContent = 'Beat 2';
        if (data.active_zone === 1) {
          this.dom.zone1Badge?.classList.add('active-hit');
          this.dom.zone2Badge?.classList.remove('active-hit');
        } else {
          this.dom.zone1Badge?.classList.remove('active-hit');
          this.dom.zone2Badge?.classList.add('active-hit');
        }
      } else {
        if (this.dom.zoneModeTag) this.dom.zoneModeTag.textContent = 'Frequency split';
        if (this.dom.zone1Desc) this.dom.zone1Desc.textContent = 'Kick / 808';
        if (this.dom.zone2Desc) this.dom.zone2Desc.textContent = 'Snare / vocal';
        this.dom.zone1Badge?.classList.remove('active-hit');
        this.dom.zone2Badge?.classList.remove('active-hit');
      }

    } else {
      document.documentElement.style.setProperty('--live-rgb-z1', `${r}, ${g}, ${b}`);
      document.documentElement.style.setProperty('--live-rgb-z2', `${r}, ${g}, ${b}`);
      this.dom.virtualLedStrip.classList.remove('dual-active');
      if (this.dom.stripFloorGlow) this.dom.stripFloorGlow.classList.remove('dual-active');
      if (this.dom.dualZoneHud) this.dom.dualZoneHud.classList.remove('active');
    }

    // 2. Hardware / WLED / BLE Connection Status
    if (data.connected) {
      this.dom.bleBadge.className = 'status-badge ble-connected';
      if (data.output_mode === 'wled') {
        this.dom.bleLabel.textContent = `WLED ${data.target_host || '192.168.1.100'}`;
        this.dom.bleBadge.title = `ESP32 WLED High-Speed DDP @ ${data.target_host || '192.168.1.100'} (${data.num_leds || 148} LEDs)`;
      } else {
        this.dom.bleLabel.textContent = 'Strip connected';
      }
    } else {
      this.dom.bleBadge.className = 'status-badge ble-disconnected';
      this.dom.bleLabel.textContent = data.output_mode === 'wled' ? 'WLED Searching...' : 'BLE Searching...';
    }
    const ipField = document.getElementById('wledIpInput');
    if (ipField && data.target_host && document.activeElement !== ipField
        && ipField.value !== data.target_host) {
      ipField.value = data.target_host;     // pre-fill, and follow auto-discovery
    }
    if (this.reconnectSince) {
      const waited = Date.now() - this.reconnectSince;
      // Skip the first second: telemetry from before the probe still shows the old state.
      if (data.connected && waited > 1000) {
        this.reconnectSince = null;
        this.showToast(`Connected to WLED ${data.target_host || ''}`.trim());
      } else if (waited > 40000) {    // a missing wled.local lookup alone can take ~30 s
        this.reconnectSince = null;
        this.showToast('WLED not found yet, still searching in the background');
      }
    }

    // 3. Audio & Power Status
    if (data.power) {
      this.dom.masterPowerBtn.classList.add('active');
      this.dom.powerBtnLabel.textContent = 'On';
    } else {
      this.dom.masterPowerBtn.classList.remove('active');
      this.dom.powerBtnLabel.textContent = 'Off';
    }

    // 4. Now Playing Metadata (from MPRIS)
    if (data.now_playing) {
      const np = data.now_playing;
      const title = np.title || 'No music detected';
      if (title !== this.lastTrackTitle) {
        this.lastTrackTitle = title;
        this.dom.trackTitle.textContent = title;
        this.dom.trackArtist.textContent = np.artist || 'Ready for playback';
        this.dom.trackAlbum.textContent = np.album || '';
      }
      if (np.duration_sec > 0) {
        // Server polls every ~1.5s and status repeats the same snapshot in between: re-sync only
        // when it changes, and let a 1s local ticker advance the position while playing.
        const snap = `${np.position_sec}|${np.duration_sec}|${np.is_playing}`;
        if (snap !== this.timelineSnap) {
          this.timelineSnap = snap;
          this.timeline = { pos: np.position_sec, dur: np.duration_sec, playing: !!np.is_playing, at: performance.now() };
          this.renderTimeline();
        }
        if (!this.timelineTimer) this.timelineTimer = setInterval(() => this.renderTimeline(), 1000);
      } else {
        this.timeline = null;
        this.dom.timeCurrent.textContent = np.position_str || '0:00';
        this.dom.timeTotal.textContent = np.length_str || '0:00';
        this.dom.trackProgressBar.style.width = `${np.progress_pct || 0}%`;
      }

      // Route album cover loading strictly through backend /api/album-art endpoint
      const artKey = `${title}_${np.artist}_${np.art_url}`;
      if (artKey !== this.lastArtKey) {
        this.lastArtKey = artKey;
        this.dom.albumArtImg.src = `/api/album-art?t=${Date.now()}`;
      }

      // Audio-reactive beat punch on album cover and pulse halo ring
      if (data.beat) {
        this.dom.albumArtWrapper?.classList.add('beat-hit');
        this.dom.artPulseRing?.classList.add('pulse');
        clearTimeout(this.beatPulseTimer);
        this.beatPulseTimer = setTimeout(() => {
          this.dom.albumArtWrapper?.classList.remove('beat-hit');
          this.dom.artPulseRing?.classList.remove('pulse');
        }, 130);
      }
    }

    // 4b. Dynamic Album Cover Palette & Swatches Sync
    if (data.album_palette) {
      const ap = data.album_palette;
      this.palettes['album'] = ap;
      const c = ap.colors;
      if (c && c.beat && c.body && c.dark) {
        document.documentElement.style.setProperty('--album-beat-rgb', `${c.beat[0]}, ${c.beat[1]}, ${c.beat[2]}`);
        document.documentElement.style.setProperty('--album-body-rgb', `${c.body[0]}, ${c.body[1]}, ${c.body[2]}`);
        document.documentElement.style.setProperty('--album-dark-rgb', `${c.dark[0]}, ${c.dark[1]}, ${c.dark[2]}`);
        document.documentElement.style.setProperty('--album-peak-rgb', `${c.peak[0]}, ${c.peak[1]}, ${c.peak[2]}`);
      }

      // Update Album Palette Pill in palettes bar if rendered
      const albumPill = document.getElementById('palettePill_album');
      if (albumPill && c) {
        const titleEl = albumPill.querySelector('.palette-pill-title');
        if (titleEl) titleEl.textContent = ap.name;
        const slices = albumPill.querySelectorAll('.palette-color-slice');
        if (slices.length >= 5) {
          slices[0].style.background = `rgb(${c.dark.join(',')})`;
          slices[1].style.background = `rgb(${c.body.join(',')})`;
          slices[2].style.background = `rgb(${c.beat.join(',')})`;
          slices[3].style.background = `rgb(${c.peak.join(',')})`;
          slices[4].style.background = `rgb(${c.drop.join(',')})`;
        }
      }
    }

    if (data.album_sync !== undefined && this.albumSyncEnabled !== data.album_sync) {
      this.albumSyncEnabled = data.album_sync;
    }

    // 5. Active Mode & Palette Indicators (DOM updates cached)
    const effectiveMode = data.effective_mode || data.mode;
    if (data.mode === 'vibe_match' || data.mode === 'vibe_curator') {
      const patId = data.vibe_info?.curated_hw_pattern ? `#${data.vibe_info.curated_hw_pattern} ` : '';
      const patName = data.vibe_info?.curated_pattern_name || (data.vibe_info?.curated_mode || effectiveMode).replace(/^(?:hw_pattern_|pattern_)/, '#');
      this.dom.activeModeBadge.textContent = `Vibe Match, ${patId}${patName}`;
    } else {
      this.dom.activeModeBadge.textContent = this.prettyMode(effectiveMode);
    }

    if (Array.isArray(data.custom_color) && this.paintColorStudio) {
      this.paintColorStudio(data.custom_color.map(Number));
    }

    if (this.lastMode !== data.mode) {
      this.lastMode = data.mode;
      document.querySelectorAll('.mode-card').forEach(card => {
        if (
          card.dataset.mode === data.mode ||
          (data.mode === 'autopilot' && card.dataset.mode === 'autopilot') ||
          ((data.mode === 'vibe_match' || data.mode === 'vibe_curator') && card.dataset.mode === 'vibe_match')
        ) {
          card.classList.add('active');
        } else {
          card.classList.remove('active');
        }
      });
    }

    if (this.lastPalette !== data.palette) {
      this.lastPalette = data.palette;
      this.updateActivePaletteLabels(data.palette);
    }

    // 6. Audio DSP Reactive Gauges
    this.dom.rmsMeterText.textContent = `RMS ${(data.rms * 100).toFixed(1)}`;

    // Kick gauge
    if (data.beat) {
      this.dom.gaugeKick.classList.add('active');
      this.dom.kickStatusText.textContent = 'Hit';
    } else {
      this.dom.gaugeKick.classList.remove('active');
      this.dom.kickStatusText.textContent = 'Idle';
    }

    // Vocal gauge
    if (data.vocal) {
      this.dom.gaugeVocal.classList.add('active');
      const pitchPct = Math.round((data.vocal_pitch || 0.5) * 100);
      this.dom.vocalStatusText.textContent = `Pitch ${pitchPct}%`;
    } else {
      this.dom.gaugeVocal.classList.remove('active');
      this.dom.vocalStatusText.textContent = 'No voice';
    }

    // Tension gauge
    const tensionPct = Math.round((data.tension || 0) * 100);
    this.dom.tensionStatusText.textContent = `${tensionPct}%`;
    if (tensionPct > 35) {
      this.dom.gaugeTension.classList.add('active');
    } else {
      this.dom.gaugeTension.classList.remove('active');
    }

    // Drop gauge
    if (data.is_drop) {
      this.dom.gaugeDrop.classList.add('active');
      this.dom.dropStatusText.textContent = 'Drop';
    } else {
      this.dom.gaugeDrop.classList.remove('active');
      this.dom.dropStatusText.textContent = tensionPct > 35 ? 'Building' : 'Armed';
    }

    // AI MER Affective State & Safety Badges
    if (data.affect_quadrant && this.dom.merQuadrantText) {
      this.dom.merQuadrantText.textContent = data.affect_quadrant;
      this.dom.merQuadrantText.className = 'mer-quadrant-badge ' + data.affect_quadrant.toLowerCase();
      const vSign = data.valence >= 0 ? '+' : '';
      const aSign = data.arousal >= 0 ? '+' : '';
      this.dom.merCoordsText.textContent = `V ${vSign}${data.valence.toFixed(2)}  A ${aSign}${data.arousal.toFixed(2)}`;
    }

    // Russell's Circumplex 2D Emotion Radar Target Blip
    if (this.dom.radarTargetDot && data.valence !== undefined && data.arousal !== undefined) {
      const xPct = ((data.valence + 1.0) / 2.0) * 100;
      const yPct = (1.0 - (data.arousal + 1.0) / 2.0) * 100;
      this.dom.radarTargetDot.style.left = `${Math.min(92, Math.max(8, xPct))}%`;
      this.dom.radarTargetDot.style.top = `${Math.min(92, Math.max(8, yPct))}%`;
    }

    // Persistent Bottom Quick Dock Sync
    if (this.dom.dockActiveMode) {
      this.dom.dockActiveMode.textContent = this.prettyMode(effectiveMode);
    }
    const nativeActive = data.wled_native_fx !== undefined && data.wled_native_fx !== null;
    if (data.wled_native_pal !== undefined) this.wledPal = data.wled_native_pal;
    if (nativeActive !== this.wledNativeActive) {
      this.wledNativeActive = nativeActive;
      this.renderPaletteSelect();   // Colors/Tuning follow whichever catalog is live
    } else {
      this.syncPaletteSelect();
    }
    if (this.dom.rgbColorChip && data.rgb) {
    }

    // Theater Mode Live Sync
    if (this.dom.theaterOverlay?.classList.contains('active')) {
      if (this.dom.theaterTitle && data.now_playing?.title) this.dom.theaterTitle.textContent = data.now_playing.title;
      if (this.dom.theaterArtist && data.now_playing?.artist) this.dom.theaterArtist.textContent = data.now_playing.artist;
      if (this.dom.theaterModeBadge) this.dom.theaterModeBadge.textContent = this.prettyMode(effectiveMode);
      if (this.dom.theaterEmotionBadge && data.affect_quadrant) this.dom.theaterEmotionBadge.textContent = data.affect_quadrant;
      if (this.dom.theaterRgbBadge) this.dom.theaterRgbBadge.textContent = `RGB(${this.ledRgb.join(', ')})`;
    }

    if (this.dom.antiStrobeBadge) {
      if (data.anti_strobe_active) {
        this.dom.antiStrobeBadge.textContent = 'Limiting flashes';
        this.dom.antiStrobeBadge.className = 'safety-badge active-warning';
      } else {
        this.dom.antiStrobeBadge.textContent = 'On';
        this.dom.antiStrobeBadge.className = 'safety-badge safe';
      }
    }

    if (this.dom.circadianBadge) {
      if (data.circadian_active) {
        const attPct = Math.round((1.0 - (data.melanopic_attenuation || 0.45)) * 100);
        this.dom.circadianBadge.textContent = `Night, blue down ${attPct}%`;
        this.dom.circadianBadge.className = 'safety-badge night';
      } else {
        this.dom.circadianBadge.textContent = 'Day';
        this.dom.circadianBadge.className = 'safety-badge day';
      }
    }

    // 7. 210 Factory Hardware IC Patterns Telemetry Sync
    if (data.hardware_pattern_idx) {
      const pid = data.hardware_pattern_idx;
      if (this.currentPatternId !== pid) {
        this.currentPatternId = pid;
        this.activePatternData = this.patterns.find(p => p.id === pid) || this.activePatternData;
        if (this.dom.patternJumpInput && document.activeElement !== this.dom.patternJumpInput) {
          this.dom.patternJumpInput.value = pid;
        }
        document.querySelectorAll('#hwPatternsGrid .hw-card').forEach(c => {
          c.classList.toggle('active', parseInt(c.dataset.id) === pid);
        });
      }

      if (this.dom.activeHwPatternBadge) {
        const pName = data.hardware_pattern_name || (this.activePatternData ? this.activePatternData.name : `Pattern #${pid}`);
        const syncTag = data.hardware_music_reactive ? ' [beat sync]' : '';
        this.dom.activeHwPatternBadge.textContent = `Active: Pattern #${pid} - ${pName}${syncTag}`;
      }

      if (data.mode && data.mode.startsWith('hw_pattern_')) {
        this.dom.activeModeBadge.textContent = `#${pid} ${data.hardware_pattern_name || ''}`;
      }
    }

    // 7b. WLED Native 220 Effects Telemetry Sync
    if (data.wled_native_fx !== undefined && data.wled_native_fx !== null) {
      const wfx = data.wled_native_fx;
      if (this.currentWledFx !== wfx || this.wledCardsCleared) {
        this.currentWledFx = wfx;
        this.wledCardsCleared = false;
        if (this.dom.wledJumpInput && document.activeElement !== this.dom.wledJumpInput) {
          this.dom.wledJumpInput.value = wfx;
        }
        document.querySelectorAll('#wledEffectsGrid .hw-card').forEach(c => {
          c.classList.toggle('active', parseInt(c.dataset.id) === wfx);
        });
      }

      if (this.dom.activeWledBadge) {
        this.dom.activeWledBadge.textContent = `Active: #${wfx} ${data.wled_native_fx_name || ''}`;
      }

      if (data.mode && data.mode.startsWith('wled_')) {
        this.dom.activeModeBadge.textContent = `WLED #${wfx} ${data.wled_native_fx_name || ''}`;
      }
    } else {
      // No native effect runs: no WLED card is active (the next pick re-marks one).
      document.querySelectorAll('#wledEffectsGrid .hw-card.active').forEach(c => {
        c.classList.remove('active');
      });
      this.wledCardsCleared = true;   // the same effect started again must re-mark its card
    }

    // Dynamic Hardware Live Speed & High-Contrast Beat Speed Ramp HUD
    if (data.hardware_speed !== undefined) {
      if (this.dom.hwLiveSpeedNum) {
        this.dom.hwLiveSpeedNum.textContent = `${data.hardware_speed} / 100`;
      }

      const phase = data.hw_ramp_phase || 'DIP';
      if (this.dom.hwSpeedRampFill) {
        this.dom.hwSpeedRampFill.style.width = `${Math.min(100, Math.max(5, data.hardware_speed))}%`;
        if (phase === 'BURST') {
          this.dom.hwSpeedRampFill.className = 'hw-speed-ramp-fill burst';
        } else if (phase === 'DECAY') {
          this.dom.hwSpeedRampFill.className = 'hw-speed-ramp-fill decay';
        } else {
          this.dom.hwSpeedRampFill.className = 'hw-speed-ramp-fill dip';
        }
      }

      const isVocalActive = data.hw_texture_mode === 'vocal';
      if (this.dom.hwLiveSpeedDot) {
        if (data.hardware_music_reactive) {
          if (isVocalActive) {
            const isVocalSurge = data.hardware_speed > (data.hardware_manual_speed || 50) + 3;
            this.dom.hwLiveSpeedDot.classList.toggle('vocal-punch', isVocalSurge);
            this.dom.hwLiveSpeedDot.classList.remove('punch');
          } else {
            const isBurst = phase === 'BURST' || data.hardware_speed >= 75;
            this.dom.hwLiveSpeedDot.classList.toggle('punch', isBurst);
            this.dom.hwLiveSpeedDot.classList.remove('vocal-punch');
          }
        } else {
          this.dom.hwLiveSpeedDot.classList.remove('punch', 'vocal-punch');
        }
      }

      if (this.dom.hwSpeedModeTag) {
        if (!data.hardware_music_reactive) {
          this.dom.hwSpeedModeTag.textContent = 'Fixed speed';
          this.dom.hwSpeedModeTag.className = 'hw-speed-mode-tag fixed';
        } else if (isVocalActive) {
          if (data.hardware_speed_mode === 'vocal') {
            this.dom.hwSpeedModeTag.textContent = 'Vocal lock';
          } else {
            this.dom.hwSpeedModeTag.textContent = 'Vocal flow';
          }
          this.dom.hwSpeedModeTag.className = 'hw-speed-mode-tag vocal';
        } else {
          // Beat dominant - reflect ramp state machine:
          if (phase === 'BURST') {
            this.dom.hwSpeedModeTag.textContent = 'Beat sprint';
            this.dom.hwSpeedModeTag.className = 'hw-speed-mode-tag surge';
          } else if (phase === 'DECAY') {
            this.dom.hwSpeedModeTag.textContent = 'Slowing';
            this.dom.hwSpeedModeTag.className = 'hw-speed-mode-tag';
          } else {
            // Valley dip
            if (data.hardware_speed <= 25) {
              this.dom.hwSpeedModeTag.textContent = 'Low point';
              this.dom.hwSpeedModeTag.className = 'hw-speed-mode-tag crawl';
            } else {
              this.dom.hwSpeedModeTag.textContent = 'Beat sync';
              this.dom.hwSpeedModeTag.className = 'hw-speed-mode-tag';
            }
          }
        }
      }
    }

    if (data.hardware_speed_mode !== undefined && this.dom.hwModePillButtons) {
      this.dom.hwModePillButtons.forEach(b => {
        b.classList.toggle('active', b.dataset.mode === data.hardware_speed_mode);
      });
    }

    if (data.hardware_music_reactive !== undefined && this.dom.hwMusicReactiveToggle) {
      if (this.dom.hwMusicReactiveToggle.checked !== data.hardware_music_reactive && document.activeElement !== this.dom.hwMusicReactiveToggle) {
        this.dom.hwMusicReactiveToggle.checked = data.hardware_music_reactive;
      }
    }

    if (data.hardware_manual_speed !== undefined && this.dom.hwBaseSpeedSlider) {
      if (document.activeElement !== this.dom.hwBaseSpeedSlider && Math.abs(parseInt(this.dom.hwBaseSpeedSlider.value) - data.hardware_manual_speed) > 2) {
        this.dom.hwBaseSpeedSlider.value = data.hardware_manual_speed;
        if (this.dom.hwBaseSpeedVal) {
          this.dom.hwBaseSpeedVal.textContent = `${data.hardware_manual_speed}%`;
        }
      }
    }

    // Color Order Telemetry Sync
    if (data.color_order && this.dom.colorOrderPills) {
      const activePill = this.dom.colorOrderPills.querySelector(`.order-pill[data-order="${data.color_order}"]`);
      if (activePill && !activePill.classList.contains('active')) {
        this.dom.colorOrderPills.querySelectorAll('.order-pill').forEach(b => b.classList.remove('active'));
        activePill.classList.add('active');
      }
      if (this.dom.currentColorOrderBadge) {
        this.dom.currentColorOrderBadge.textContent = `${data.color_order.toUpperCase()} (Active)`;
      }
    }
  }

  /* -------------------------------------------------------------------------
   * Canvas Spectrum & Virtual LED Strip Render Loop (60 FPS Smooth)
   * ------------------------------------------------------------------------- */
  startCanvasLoop() {
    const render = () => {
      this.renderSpectrumCanvas();
      if (this.stripDirty) {
        this.stripDirty = false;
        this.drawStrip(this.dom.virtualLedStrip);
        if (this.dom.theaterOverlay?.classList.contains('active')) this.drawStrip(this.dom.theaterStrip);
      }
      requestAnimationFrame(render);
    };
    requestAnimationFrame(render);
  }

  hexToRgb(hex) {
    if (!hex) {
      const def = [255, 255, 255];
      def.r = 255; def.g = 255; def.b = 255;
      return def;
    }
    const clean = hex.replace('#', '');
    const num = parseInt(clean, 16);
    const r = (num >> 16) & 255;
    const g = (num >> 8) & 255;
    const b = num & 255;
    const arr = [r, g, b];
    arr.r = r;
    arr.g = g;
    arr.b = b;
    return arr;
  }

  drawSpectrum(ctx, w, h, spacing) {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(237, 237, 237, 0.08)';
    for (let i = 0; i <= 4; i++) ctx.fillRect(0, Math.min(h - 1, Math.round((h * i) / 4)), w, 1);

    const bins = this.telemetry?.spectrum;
    if (!bins) return;
    const count = bins.length;
    const barW = Math.max(2, (w - spacing * (count - 1)) / count);
    const [r, g, b] = this.ledRgb;

    for (let i = 0; i < count; i++) {
      const x = i * (barW + spacing);
      const barH = Math.max(1, bins[i] * (h - 8));
      ctx.fillStyle = `rgb(${r}, ${g}, ${b})`;
      ctx.fillRect(x, h - barH, barW, barH);
      ctx.fillStyle = '#a1a1a6';
      ctx.fillRect(x, h - Math.max(1, this.peaks[i] * (h - 8)) - 2, barW, 1);
    }

    if (this.telemetry.dual_mode) {
      ctx.fillStyle = 'rgba(237, 237, 237, 0.14)';
      ctx.fillRect(Math.round((count / 2) * (barW + spacing) - spacing / 2), 0, 1, h);
    }
  }

  renderSpectrumCanvas() {
    const bins = this.telemetry?.spectrum;
    if (bins) {
      for (let i = 0; i < bins.length; i++) {
        this.peaks[i] = bins[i] >= this.peaks[i] ? bins[i] : Math.max(0, this.peaks[i] - this.peakDecay);
      }
    }
    this.drawSpectrum(this.ctx, this.canvasDisplayWidth, this.canvasDisplayHeight, 2);

    if (this.dom.theaterOverlay?.classList.contains('active') && this.dom.theaterCanvas) {
      const c = this.dom.theaterCanvas;
      this.drawSpectrum(c.getContext('2d'), c.width, c.height, 4);
    }
  }
}

// Instantiate on DOM load
window.addEventListener('DOMContentLoaded', () => {
  window.luminaStation = new LuminaStation();
});

// The desktop host calls this when it hides, minimizes or shows the window.
window.luminaHostHidden = (hidden) => {
  const station = window.luminaStation;
  if (station) { station.hostHidden = !!hidden; station.sendVisibility(); }
};
