-- ============================================================================
-- Cesium — shop catalog (items, medals, capsules)
-- Item art lives in the client (src/features/avatar/art.tsx) keyed by id.
-- ============================================================================

insert into public.items (id, name, description, slot, rarity, price, sort) values
  -- Head
  ('head_cap',        'Ball Cap',          'A classic.',                               'head', 'common',    null, 1),
  ('head_beanie',     'Beanie',            'Cozy and cool.',                           'head', 'common',    30,   2),
  ('head_bandana',    'Bandana',           'Ready for anything.',                      'head', 'common',    null, 3),
  ('head_party',      'Party Hat',         'Every day is a celebration.',              'head', 'common',    30,   4),
  ('head_cat',        'Cat Ears',          'Purr-fect.',                               'head', 'common',    null, 5),
  ('head_headphones', 'Headphones',        'Lo-fi beats to study to.',                 'head', 'uncommon',  null, 6),
  ('head_chef',       'Chef Hat',          'Cooking up answers.',                      'head', 'uncommon',  null, 7),
  ('head_cowboy',     'Cowboy Hat',        'Yeehaw.',                                  'head', 'uncommon',  null, 8),
  ('head_flowers',    'Flower Crown',      'Fresh picked.',                            'head', 'uncommon',  null, 9),
  ('head_bunny',      'Bunny Ears',        'Hop to it.',                               'head', 'uncommon',  null, 10),
  ('head_tophat',     'Top Hat',           'Very distinguished.',                      'head', 'rare',      null, 11),
  ('head_wizard',     'Wizard Hat',        'Knows every answer. Probably.',            'head', 'rare',      null, 12),
  ('head_viking',     'Viking Helmet',     'Raid the leaderboard.',                    'head', 'rare',      null, 13),
  ('head_propeller',  'Propeller Cap',     'Brain power, literally.',                  'head', 'rare',      null, 14),
  ('head_grad',       'Graduation Cap',    'Class dismissed.',                         'head', 'rare',      null, 15),
  ('head_crown',      'Royal Crown',       'Ruler of the classroom.',                  'head', 'epic',      null, 16),
  ('head_halo',       'Halo',              'Perfect attendance.',                      'head', 'epic',      null, 17),
  ('head_horns',      'Little Horns',      'Mischief managed.',                        'head', 'epic',      null, 18),
  ('head_astronaut',  'Astronaut Helmet',  'One small step for a student.',            'head', 'legendary', null, 19),
  ('head_atom',       'Orbit Crown',       'Electrons in perfect orbit.',              'head', 'mythic',    null, 20),
  -- Face
  ('face_glasses',    'Round Glasses',     'Studious.',                                'face', 'common',    30,   1),
  ('face_shades',     'Shades',            'Too cool for school.',                     'face', 'common',    40,   2),
  ('face_mustache',   'Mustache',          'Distinguished.',                           'face', 'common',    null, 3),
  ('face_blush',      'Blush',             'Aww.',                                     'face', 'common',    null, 4),
  ('face_goggles',    'Lab Goggles',       'Safety first.',                            'face', 'uncommon',  null, 5),
  ('face_star',       'Star Glasses',      'Born to shine.',                           'face', 'uncommon',  null, 6),
  ('face_heart',      'Heart Glasses',     'Love learning.',                           'face', 'uncommon',  null, 7),
  ('face_3d',         '3D Glasses',        'Whoa.',                                    'face', 'uncommon',  null, 8),
  ('face_monocle',    'Monocle',           'Indubitably.',                             'face', 'rare',      null, 9),
  ('face_eyepatch',   'Eyepatch',          'Arr.',                                     'face', 'rare',      null, 10),
  ('face_ninja',      'Ninja Mask',        'Silent but smart.',                        'face', 'rare',      null, 11),
  ('face_visor',      'Cyber Visor',       'Seeing the future.',                       'face', 'epic',      null, 12),
  ('face_laser',      'Laser Eyes',        'Focus mode: ON.',                          'face', 'legendary', null, 13),
  -- Body
  ('body_bowtie',     'Bow Tie',           'Dapper.',                                  'body', 'common',    30,   1),
  ('body_scarf',      'Scarf',             'Warm and stylish.',                        'body', 'common',    30,   2),
  ('body_tie',        'Necktie',           'Business casual.',                         'body', 'common',    null, 3),
  ('body_hoodie',     'Hoodie',            'Comfy.',                                   'body', 'uncommon',  null, 4),
  ('body_backpack',   'Backpack',          'Packed for class.',                        'body', 'uncommon',  null, 5),
  ('body_lei',        'Flower Lei',        'Aloha.',                                   'body', 'uncommon',  null, 6),
  ('body_labcoat',    'Lab Coat',          'Official scientist.',                      'body', 'rare',      null, 7),
  ('body_chain',      'Gold Chain',        'Bling.',                                   'body', 'rare',      null, 8),
  ('body_cape',       'Hero Cape',         'Saving the day.',                          'body', 'epic',      null, 9),
  ('body_wings',      'Wings',             'Soaring grades.',                          'body', 'epic',      null, 10),
  ('body_jetpack',    'Jetpack',           'To the top of the leaderboard.',           'body', 'legendary', null, 11),
  ('body_flames',     'Plasma Aura',       'Burning with knowledge.',                  'body', 'mythic',    null, 12),
  -- Backgrounds
  ('bg_lab',          'The Lab',           'Where it all began.',                      'background', 'common',    null, 1),
  ('bg_sunset',       'Sunset',            'Golden hour.',                             'background', 'common',    40,   2),
  ('bg_ocean',        'Ocean',             'Deep thoughts.',                           'background', 'common',    40,   3),
  ('bg_forest',       'Forest',            'Fresh air.',                               'background', 'common',    40,   4),
  ('bg_snow',         'Snowfall',          'Snow day!',                                'background', 'common',    40,   5),
  ('bg_space',        'Deep Space',        'To infinity.',                             'background', 'uncommon',  90,   6),
  ('bg_city',         'Night City',        'City lights.',                             'background', 'uncommon',  90,   7),
  ('bg_candy',        'Candy Land',        'Sweet.',                                   'background', 'uncommon',  null, 8),
  ('bg_grid',         'Synthwave',         'Retro future.',                            'background', 'uncommon',  90,   9),
  ('bg_matrix',       'Code Rain',         'There is no spoon.',                       'background', 'rare',      null, 10),
  ('bg_aurora',       'Aurora',            'Northern lights.',                         'background', 'rare',      null, 11),
  ('bg_rainbow',      'Rainbow',           'All the colors.',                          'background', 'rare',      null, 12),
  ('bg_volcano',      'Volcano',           'Hot streak.',                              'background', 'epic',      null, 13),
  ('bg_gold',         'Gold Vault',        'Rich in knowledge.',                       'background', 'epic',      null, 14),
  ('bg_galaxy',       'Galaxy',            'A universe of ideas.',                     'background', 'legendary', null, 15),
  ('bg_cesium',       'Cesium Glow',       'Element 55, glowing blue.',                'background', 'mythic',    null, 16),
  -- Medals (earned, never sold)
  ('medal_welcome',     'Welcome Aboard',   'Joined your first class.',                'medal', 'common',    null, 1),
  ('medal_first_game',  'Game On',          'Played your first live game.',            'medal', 'common',    null, 2),
  ('medal_first_win',   'Victory',          'Won a live game.',                        'medal', 'rare',      null, 3),
  ('medal_champion',    'Champion',         'Won 5 live games.',                       'medal', 'epic',      null, 4),
  ('medal_perfect',     'Perfect Score',    'Got 100% on an assignment.',              'medal', 'rare',      null, 5),
  ('medal_scholar',     'Scholar',          'Finished 10 assignments.',                'medal', 'uncommon',  null, 6),
  ('medal_sharp',       'Sharp Mind',       'Answered 100 questions correctly.',       'medal', 'rare',      null, 7),
  ('medal_collector',   'Collector',        'Collected 10 items.',                     'medal', 'uncommon',  null, 8),
  ('medal_big_spender', 'Big Spender',      'Spent 1,000 coins in the shop.',          'medal', 'epic',      null, 9),
  ('medal_streak',      'On a Roll',        'Claimed your daily reward 7 days in a row.', 'medal', 'rare',   null, 10),
  ('medal_educator',    'Educator',         'Teaches on Cesium.',                      'medal', 'legendary', null, 11);

insert into public.packs (id, name, description, price, color, sort) values
  ('starter', 'Starter Capsule', 'Mostly commons with a shot at something rare.',      25,  '#4c9a2a', 1),
  ('lab',     'Lab Capsule',     'Every item except mythics. Better odds at epics.',   60,  '#6440c8', 2),
  ('cosmic',  'Cosmic Capsule',  'Rare or better, guaranteed. The only mythic source.', 150, '#d65db1', 3);

insert into public.pack_items (pack_id, item_id, weight)
select 'starter', id, case rarity when 'common' then 60 when 'uncommon' then 30 when 'rare' then 10 end
  from public.items where slot <> 'medal' and rarity in ('common','uncommon','rare');

insert into public.pack_items (pack_id, item_id, weight)
select 'lab', id, case rarity when 'common' then 40 when 'uncommon' then 30 when 'rare' then 18 when 'epic' then 9 when 'legendary' then 3 end
  from public.items where slot <> 'medal' and rarity in ('common','uncommon','rare','epic','legendary');

insert into public.pack_items (pack_id, item_id, weight)
select 'cosmic', id, case rarity when 'rare' then 60 when 'epic' then 28 when 'legendary' then 10 when 'mythic' then 2 end
  from public.items where slot <> 'medal' and rarity in ('rare','epic','legendary','mythic');
