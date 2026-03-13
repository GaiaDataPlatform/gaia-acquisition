-- =============================================================================
-- 05_seed.sql
-- Dati iniziali: tipologie attività e relativi event templates
-- Modificabili via web-app dopo il primo avvio
-- =============================================================================

SET search_path TO gaia, public;

-- ---------------------------------------------------------------------------
-- TIPOLOGIE DI ATTIVITÀ
-- ---------------------------------------------------------------------------

INSERT INTO gaia.activity_types (id, name, description, color, is_transect, sort_order) VALUES
    ('a1000000-0000-0000-0000-000000000001', 'CTD',
     'Sonda CTD con rosetta Niskin. Profilo verticale di conducibilità, temperatura, pressione e parametri derivati.',
     '#3B82F6', FALSE, 1),

    ('a1000000-0000-0000-0000-000000000002', 'Box-Corer',
     'Carotatore a scatola per prelievo di sedimento indisturbato dal fondale.',
     '#8B5CF6', FALSE, 2),

    ('a1000000-0000-0000-0000-000000000003', 'Transetto Multibeam',
     'Transetto di rilievo batimetrico con ecoscandaglio multifascio.',
     '#10B981', TRUE, 3),

    ('a1000000-0000-0000-0000-000000000004', 'Ferrybox',
     'Acquisizione continua di parametri superficiali (TSG). Attività longrunning, dura per giorni.',
     '#F59E0B', TRUE, 4),

    ('a1000000-0000-0000-0000-000000000005', 'Rete a strascico',
     'Campionamento biologico con rete.',
     '#EF4444', TRUE, 5),

    ('a1000000-0000-0000-0000-000000000006', 'ROV',
     'Operazione con veicolo sottomarino ROV.',
     '#06B6D4', FALSE, 6),

    ('a1000000-0000-0000-0000-000000000007', 'Transetto ADCP',
     'Transetto di misura correntometrica con ADCP.',
     '#84CC16', TRUE, 7);

-- ---------------------------------------------------------------------------
-- EVENT TEMPLATES
-- ---------------------------------------------------------------------------

-- CTD: inizio cast → max depth → fine cast
INSERT INTO gaia.event_templates
    (activity_type_id, event_name, label, sort_order, is_required, has_numeric_value, numeric_label, numeric_unit)
VALUES
    ('a1000000-0000-0000-0000-000000000001', 'inizio_cast',  'Inizio Cast',       1, TRUE,  FALSE, NULL,            NULL),
    ('a1000000-0000-0000-0000-000000000001', 'max_depth',    'Massima Profondità',2, FALSE, TRUE,  'Profondità',    'm'),
    ('a1000000-0000-0000-0000-000000000001', 'fine_cast',    'Fine Cast',         3, TRUE,  FALSE, NULL,            NULL);

-- Box-Corer: inizio cast → touch down → fine cast
INSERT INTO gaia.event_templates
    (activity_type_id, event_name, label, sort_order, is_required, has_numeric_value, numeric_label, numeric_unit)
VALUES
    ('a1000000-0000-0000-0000-000000000002', 'inizio_cast',  'Inizio Cast',   1, TRUE,  FALSE, NULL,         NULL),
    ('a1000000-0000-0000-0000-000000000002', 'touch_down',   'Touch Down',    2, FALSE, TRUE,  'Profondità', 'm'),
    ('a1000000-0000-0000-0000-000000000002', 'fine_cast',    'Fine Cast',     3, TRUE,  FALSE, NULL,         NULL);

-- Transetto Multibeam: inizio transetto → fine transetto
INSERT INTO gaia.event_templates
    (activity_type_id, event_name, label, sort_order, is_required, has_numeric_value, numeric_label, numeric_unit)
VALUES
    ('a1000000-0000-0000-0000-000000000003', 'inizio_transetto', 'Inizio Transetto', 1, TRUE, FALSE, NULL, NULL),
    ('a1000000-0000-0000-0000-000000000003', 'fine_transetto',   'Fine Transetto',   2, TRUE, FALSE, NULL, NULL);

-- Ferrybox: start acquisizione → stop acquisizione
INSERT INTO gaia.event_templates
    (activity_type_id, event_name, label, sort_order, is_required, has_numeric_value, numeric_label, numeric_unit)
VALUES
    ('a1000000-0000-0000-0000-000000000004', 'start_acquisizione', 'Start Acquisizione', 1, TRUE, FALSE, NULL, NULL),
    ('a1000000-0000-0000-0000-000000000004', 'stop_acquisizione',  'Stop Acquisizione',  2, TRUE, FALSE, NULL, NULL);

-- Rete a strascico: inizio cala → fondo → inizio salpamento → fine salpamento
INSERT INTO gaia.event_templates
    (activity_type_id, event_name, label, sort_order, is_required, has_numeric_value, numeric_label, numeric_unit)
VALUES
    ('a1000000-0000-0000-0000-000000000005', 'inizio_cala',        'Inizio Cala',        1, TRUE,  FALSE, NULL,         NULL),
    ('a1000000-0000-0000-0000-000000000005', 'fondo',              'Fondo',              2, FALSE, TRUE,  'Profondità', 'm'),
    ('a1000000-0000-0000-0000-000000000005', 'inizio_salpamento',  'Inizio Salpamento',  3, TRUE,  FALSE, NULL,         NULL),
    ('a1000000-0000-0000-0000-000000000005', 'fine_salpamento',    'Fine Salpamento',    4, TRUE,  FALSE, NULL,         NULL);

-- ROV: in acqua → fondo → risalita → fuori acqua
INSERT INTO gaia.event_templates
    (activity_type_id, event_name, label, sort_order, is_required, has_numeric_value, numeric_label, numeric_unit)
VALUES
    ('a1000000-0000-0000-0000-000000000006', 'in_acqua',     'ROV in Acqua',   1, TRUE,  FALSE, NULL,         NULL),
    ('a1000000-0000-0000-0000-000000000006', 'fondo',        'Fondo',          2, FALSE, TRUE,  'Profondità', 'm'),
    ('a1000000-0000-0000-0000-000000000006', 'risalita',     'Inizio Risalita',3, FALSE, FALSE, NULL,         NULL),
    ('a1000000-0000-0000-0000-000000000006', 'fuori_acqua',  'ROV Fuori Acqua',4, TRUE,  FALSE, NULL,         NULL);

-- Transetto ADCP: inizio → fine
INSERT INTO gaia.event_templates
    (activity_type_id, event_name, label, sort_order, is_required, has_numeric_value, numeric_label, numeric_unit)
VALUES
    ('a1000000-0000-0000-0000-000000000007', 'inizio_transetto', 'Inizio Transetto', 1, TRUE, FALSE, NULL, NULL),
    ('a1000000-0000-0000-0000-000000000007', 'fine_transetto',   'Fine Transetto',   2, TRUE, FALSE, NULL, NULL);

DO $$ BEGIN
  RAISE NOTICE 'Dati seed inseriti: % tipologie attività.', (SELECT COUNT(*) FROM gaia.activity_types);
END $$;
