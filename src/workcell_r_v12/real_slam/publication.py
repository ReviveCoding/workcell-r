"""Import immutable producer packets without promoting unqualified native data."""
from __future__ import annotations
from dataclasses import dataclass
import math
import re
from workcell_r_v10.real_slam.contracts import Publication, TaskFrameGate, FrameBinding


@dataclass(frozen=True)
class ProducerQualification:
    binary_sha256: str
    patch_sha256: str
    evidence_id: str
    map_writer_lock_audit_passed: bool
    concurrent_reset_stress_passed: bool
    source_kind: str='native_build_and_concurrency_validation'

    def __post_init__(self):
        if any(re.fullmatch('[0-9a-f]{64}',x) is None for x in (self.binary_sha256,self.patch_sha256)):
            raise ValueError('Exact binary and patch identities required')
        if not self.evidence_id or self.source_kind not in ('native_build_and_concurrency_validation','synthetic_contract_fixture'):
            raise ValueError('Invalid producer qualification evidence')


def publication_from_packet(packet,qualification=None,*,allow_fixture=False):
    required={'source_id','captured_at','available_at','tracking_state','map_id','map_revision',
              'world_from_camera','snapshot_under_map_lock','pose_valid','binary_sha256','patch_sha256'}
    if not required<=packet.keys():raise ValueError('Incomplete producer packet')
    integers=('tracking_state','map_id','map_revision')
    if any(not isinstance(packet[k],int) or isinstance(packet[k],bool) for k in integers):
        raise ValueError('Invalid integer packet identity')
    for k in ('snapshot_under_map_lock','pose_valid'):
        if not isinstance(packet[k],bool):raise ValueError('Boolean producer evidence required')
    qualified=(qualification is not None
        and qualification.binary_sha256==packet['binary_sha256']
        and qualification.patch_sha256==packet['patch_sha256']
        and qualification.map_writer_lock_audit_passed
        and qualification.concurrent_reset_stress_passed
        and (qualification.source_kind=='native_build_and_concurrency_validation' or allow_fixture))
    atomic=bool(qualified and packet['snapshot_under_map_lock'])
    evidence=('qualified_producer_lock_snapshot:'+qualification.evidence_id if atomic
              else 'unqualified_producer_snapshot_no_task_authorization')
    return Publication(packet['source_id'],float(packet['captured_at']),float(packet['available_at']),
        bool(packet['tracking_state']==2 and packet['pose_valid']),packet['map_id'],packet['map_revision'],
        packet['map_id'],packet['map_revision'],tuple(packet['world_from_camera']),atomic,evidence)
