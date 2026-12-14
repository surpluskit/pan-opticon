-- Target model for the joined transparency database (PostgreSQL dialect).
--
-- Two hubs: the company (keyed by its NYS DOS ID) and the official. Every
-- other record attaches to one of them. A link that came from name matching
-- rather than a shared identifier is stored with basis = 'fuzzy' or
-- 'inferred' and must be shown that way. Every fact keeps its source and the
-- date of the record, so a person can check and dispute it.
--
-- This is a design draft for week 2 (entity resolution). The loaders that
-- fill it are written once each dataset's columns are confirmed.

CREATE TYPE link_basis AS ENUM ('exact', 'fuzzy', 'inferred');

CREATE TABLE entity (
    entity_id       BIGSERIAL PRIMARY KEY,
    dos_id          TEXT UNIQUE,              -- null for unmatched names
    name            TEXT NOT NULL,
    name_norm       TEXT NOT NULL,
    match_key       TEXT NOT NULL,
    entity_type     TEXT,                     -- LLC, domestic business corp, ...
    jurisdiction    TEXT,
    status          TEXT,
    formed_on       DATE,
    source          TEXT NOT NULL,
    source_record   TEXT NOT NULL
);
CREATE INDEX entity_match_key ON entity (match_key);

CREATE TABLE entity_address (
    entity_id       BIGINT REFERENCES entity,
    role            TEXT NOT NULL,            -- process, registered agent, principal office
    address_norm    TEXT NOT NULL,
    source          TEXT NOT NULL,
    as_of           DATE
);

-- People appear only through public roles: officials, lobbyists, donors,
-- vendor principals, parties to recorded documents.
CREATE TABLE person (
    person_id       BIGSERIAL PRIMARY KEY,
    last_name       TEXT NOT NULL,
    first_name      TEXT,
    middle          TEXT,
    name_key        TEXT NOT NULL,
    is_public_role  BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE official (
    official_id     BIGSERIAL PRIMARY KEY,
    person_id       BIGINT REFERENCES person,
    body            TEXT NOT NULL,            -- NYS Senate, NYS Assembly, NYC Council, Nassau Leg, Suffolk Leg
    district        TEXT,
    party           TEXT,
    term_start      DATE,
    term_end        DATE,
    external_ids    JSONB                     -- openleg member id, legiscan people_id, legistar id
);

CREATE TABLE bill (
    bill_id         BIGSERIAL PRIMARY KEY,
    body            TEXT NOT NULL,
    session         TEXT NOT NULL,
    print_no        TEXT NOT NULL,            -- S1234, A5678, Int 0123-2026, IR 1234-2026
    title           TEXT,
    summary         TEXT,
    status          TEXT,                     -- introduced, in committee, passed, delivered, signed, vetoed, ...
    introduced_on   DATE,
    final_action_on DATE,
    external_ids    JSONB,
    UNIQUE (body, session, print_no)
);

CREATE TABLE bill_sponsor (
    bill_id         BIGINT REFERENCES bill,
    official_id     BIGINT REFERENCES official,
    role            TEXT NOT NULL             -- sponsor, cosponsor, multisponsor
);

CREATE TABLE bill_action (
    bill_id         BIGINT REFERENCES bill,
    action_on       DATE NOT NULL,
    seq             INT NOT NULL,
    chamber         TEXT,
    action          TEXT NOT NULL,
    milestone       TEXT,                     -- introduced, committee, floor, passed both, signed, vetoed
    source          TEXT NOT NULL
);

CREATE TABLE vote (
    bill_id         BIGINT REFERENCES bill,
    official_id     BIGINT REFERENCES official,
    vote_on         DATE NOT NULL,
    vote_type       TEXT,                     -- committee, floor
    position        TEXT NOT NULL             -- aye, nay, excused, absent
);

CREATE TABLE lobbying_filing (
    filing_id       BIGSERIAL PRIMARY KEY,
    jurisdiction    TEXT NOT NULL,            -- state, NYC, county/town over threshold
    lobbyist        TEXT NOT NULL,
    client          TEXT NOT NULL,
    period_start    DATE,
    period_end      DATE,
    compensation    NUMERIC,
    expenses        NUMERIC,
    subjects        TEXT,
    bill_numbers    TEXT[],                   -- parsed from subjects; exact join to bill
    parties_lobbied TEXT,
    source          TEXT NOT NULL,
    source_record   TEXT NOT NULL
);

CREATE TABLE contribution (
    contribution_id BIGSERIAL PRIMARY KEY,
    recipient       TEXT NOT NULL,            -- candidate or committee
    recipient_official_id BIGINT REFERENCES official,
    donor_name      TEXT NOT NULL,
    donor_is_entity BOOLEAN,
    donor_employer  TEXT,
    amount          NUMERIC NOT NULL,
    given_on        DATE,
    source          TEXT NOT NULL,            -- boe_campaign_finance, nyc_cfb
    source_record   TEXT NOT NULL
    -- small donors' addresses are not stored here; see docs/legal.md
);

CREATE TABLE contract (
    contract_id     BIGSERIAL PRIMARY KEY,
    government      TEXT NOT NULL,            -- NYS, NYC, Nassau, Suffolk
    agency          TEXT,
    vendor          TEXT NOT NULL,
    amount          NUMERIC,
    start_on        DATE,
    end_on          DATE,
    purpose         TEXT,
    source          TEXT NOT NULL,
    source_record   TEXT NOT NULL
);

CREATE TABLE property_document (
    document_id     TEXT PRIMARY KEY,         -- ACRIS document id or county instrument no.
    county          TEXT NOT NULL,
    doc_type        TEXT,                     -- deed, mortgage, satisfaction, lien
    recorded_on     DATE,
    amount          NUMERIC,
    parcel          TEXT,                     -- NYC BBL or Long Island tax map number
    source          TEXT NOT NULL
);

CREATE TABLE property_party (
    document_id     TEXT REFERENCES property_document,
    party_role      TEXT NOT NULL,            -- grantor, grantee, mortgagor, mortgagee
    name            TEXT NOT NULL,
    is_entity       BOOLEAN
    -- private individuals' addresses are not loaded; see docs/legal.md
);

-- Every cross-record join lands here, with how it was made.
CREATE TABLE link (
    link_id         BIGSERIAL PRIMARY KEY,
    from_kind       TEXT NOT NULL,            -- lobbying_filing, contribution, contract, property_party, bill, person
    from_id         TEXT NOT NULL,
    to_kind         TEXT NOT NULL,            -- entity, official, bill, person
    to_id           TEXT NOT NULL,
    basis           link_basis NOT NULL,
    score           REAL,                     -- similarity for fuzzy links
    rule            TEXT NOT NULL,            -- which matching rule made it
    source          TEXT NOT NULL,
    record_date     DATE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed        BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX link_from ON link (from_kind, from_id);
CREATE INDEX link_to ON link (to_kind, to_id);
